"""
Regression runner for ZeroCost-LLC

Runs the random test (golden_model.py + cache_tb) over many seeds and reports
which seeds passed or failed.

  - The simulator is built once (make run TEST=rand_mem) on the first seed;
    later seeds only regenerate the test files and rerun ./obj_dir/Vcache_tb,
    since the testbench reads the rand_*.x files at simulation start.
  - A seed PASSES when the simulation reaches $finish, exits cleanly, has at
    least one CHECK PASSED and no ACTUAL/EXPECTED mismatch or %Error line.
  - For each failing seed, the simulation log, the request files and the VCD
    are saved to sim/sim_out/regress/seed_<seed>/.
  - A summary is written to sim/sim_out/regress/summary.csv.

Usage (from the repo root, or via make regress):
  python test/regress.py                 # 20 random seeds
  python test/regress.py -n 100          # 100 random seeds
  python test/regress.py --seeds 1 2 3   # specific seeds
  python test/regress.py -n 50 --stop-on-fail

Reproduce a failing seed:
  python test/golden_model.py <seed> && make run TEST=rand_mem
"""

import argparse
import csv
import os
import random
import shutil
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLDEN_MODEL = os.path.join("test", "golden_model.py")
SIM_BINARY = os.path.join("obj_dir", "Vcache_tb")
TEST_FILES = os.path.join("test", "test_files")
REQUEST_FILES = ["rand_addr.x", "rand_ops.x", "rand_data.x", "rand_rqstr.x", "rand_expected.x"]
VCD = os.path.join("sim", "sim_out", "cache.vcd")
OUT_DIR = os.path.join("sim", "sim_out", "regress")


def run(cmd, timeout):
    """Run a command; return (exit code, combined output, timed_out)."""
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, timeout=timeout)
        return result.returncode, result.stdout, False
    except subprocess.TimeoutExpired as e:
        out = e.stdout or ""
        if isinstance(out, bytes):
            out = out.decode(errors="replace")
        return None, out, True


def check_output(rc, out, timed_out):
    """Decide pass/fail from the simulation output."""
    lines = out.splitlines()
    checks = sum("CHECK PASSED" in l for l in lines)
    mismatches = [l for l in lines if "ACTUAL:" in l]
    errors = [l for l in lines if l.lstrip().startswith("%Error")]
    finished = any("$finish" in l for l in lines)

    if timed_out:
        reason = "timeout"
    elif "SIMULATION START" not in out:
        reason = "simulation did not start"
    elif mismatches:
        reason = mismatches[0].strip()
    elif errors:
        reason = errors[0].strip()
    elif rc != 0:
        reason = f"exit code {rc}"
    elif not finished:
        reason = "did not reach $finish"
    elif checks == 0:
        reason = "no checks ran"
    else:
        reason = ""

    return {
        "passed": reason == "",
        "checks": checks,
        "mismatches": len(mismatches),
        "reason": reason,
    }


def save_failure(seed, log):
    """Keep the log, request files and waveform of a failing seed."""
    dest = os.path.join(OUT_DIR, f"seed_{seed}")
    os.makedirs(dest, exist_ok=True)
    with open(os.path.join(dest, "sim.log"), "w") as f:
        f.write(log)
    for name in REQUEST_FILES:
        src = os.path.join(TEST_FILES, name)
        if os.path.exists(src):
            shutil.copy(src, dest)
    if os.path.exists(VCD):
        shutil.copy(VCD, dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description="Run the random cache test over many seeds.")
    parser.add_argument("-n", "--count", type=int, default=20,
                        help="number of random seeds to run (default 20)")
    parser.add_argument("--seeds", type=int, nargs="+",
                        help="run these seeds instead of random ones")
    parser.add_argument("--timeout", type=float, default=300,
                        help="seconds allowed per simulation (default 300)")
    parser.add_argument("--stop-on-fail", action="store_true",
                        help="stop at the first failing seed")
    args = parser.parse_args()

    os.chdir(REPO_ROOT)
    seeds = args.seeds or [random.randrange(2**32) for _ in range(args.count)]
    os.makedirs(OUT_DIR, exist_ok=True)

    results = []
    built = False
    for n, seed in enumerate(seeds, 1):
        # generate the test files for this seed
        rc, gen_out, _ = run([sys.executable, GOLDEN_MODEL, str(seed)], timeout=args.timeout)
        if rc != 0:
            print(gen_out)
            sys.exit(f"golden_model.py failed for seed {seed}")

        if not built:
            # first seed: build the simulator and run it (verilator output -> sim/sim_out/run.log)
            print("Building simulator (make run TEST=rand_mem) ...", flush=True)
            rc, out, timed_out = run(["make", "run", "TEST=rand_mem"], timeout=args.timeout + 600)
            if "SIMULATION START" not in out:
                print(out)
                sys.exit("Build failed - see sim/sim_out/run.log")
            built = True
        else:
            rc, out, timed_out = run([os.path.join(".", SIM_BINARY)], timeout=args.timeout)

        res = check_output(rc, out, timed_out)
        res["seed"] = seed
        log = gen_out + "\n" + out
        if not res["passed"]:
            res["saved_to"] = save_failure(seed, log)
        results.append(res)

        status = "PASS" if res["passed"] else "FAIL"
        detail = f"{res['checks']} checks" if res["passed"] else res["reason"]
        print(f"[{n}/{len(seeds)}] seed {seed:>10}  {status}  {detail}", flush=True)

        if args.stop_on_fail and not res["passed"]:
            break

    # summary
    with open(os.path.join(OUT_DIR, "summary.csv"), "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["seed", "result", "checks_passed", "mismatches", "reason"])
        for r in results:
            writer.writerow([r["seed"], "PASS" if r["passed"] else "FAIL",
                             r["checks"], r["mismatches"], r["reason"]])

    failed = [r for r in results if not r["passed"]]
    print()
    print(f"{len(results) - len(failed)}/{len(results)} seeds passed")
    if failed:
        print("Failing seeds:")
        for r in failed:
            print(f"  {r['seed']}: {r['reason']}  (saved to {r['saved_to']})")
        print("Reproduce one with: python test/golden_model.py <seed> && make run TEST=rand_mem")
    print(f"Summary: {os.path.join(OUT_DIR, 'summary.csv')}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
