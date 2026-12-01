#!/usr/bin/env python3
"""Validate generated outputs with the real client binaries.

Prefers the generated full configs (``output/*/config.*``) when
present and falls back to merging the routing fragments into the
fixtures in ``fixtures/`` otherwise. Each client's own config check
runs:

- Xray:   ``xray run -test -c config.json``
- Mihomo: ``mihomo -t -f config.yaml``
- sing-box: ``sing-box check -c config.json``

Xray loads geosite.dat/geoip.dat from its *asset* directory, not from
the config file's directory, so this script sets XRAY_LOCATION_ASSET
to the generated ``output/xray/`` directory (which already contains
the copied DAT files). Without that, Xray silently falls back to the
DAT files shipped next to the Xray binary and rejects codes such as
geoip:hk that those files do not contain — a misleading failure that
looks like a problem with the generated data.

Usage:
    python scripts/validate_outputs.py [--output output]
        [--xray-bin xray] [--mihomo-bin mihomo] [--sing-box-bin sing-box]
        [--skip xray,mihomo,sing-box]

Binaries are optional: a missing binary skips that client with a
warning instead of failing the whole validation.
"""
import argparse, json, os, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PROJECT = Path(__file__).resolve().parents[1]


def _run(name, cmd, cwd, env=None):
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, env=env)
    ok = proc.returncode == 0
    print(f"[{'OK' if ok else 'FAIL'}] {name} (exit {proc.returncode})")
    if not ok:
        print((proc.stdout + proc.stderr)[-2000:])
    return ok


def _copy_dat(output_dir, dest):
    for name in ("geosite.dat", "geoip.dat"):
        src = output_dir / "xray" / name
        if src.exists():
            shutil.copy2(src, dest / name)


def validate_xray(output_dir, binary, work):
    if not shutil.which(binary):
        print(f"[SKIP] xray: binary not found: {binary}")
        return None
    xdir = work / "xray"
    xdir.mkdir(parents=True, exist_ok=True)
    full = output_dir / "xray" / "config.json"
    if full.exists():
        # Validate the generated full config in place: DATs already
        # sit beside it in output/xray/.
        env = dict(os.environ, XRAY_LOCATION_ASSET=str(output_dir / "xray"))
        return _run("xray", [binary, "run", "-test", "-c", str(full)], output_dir / "xray", env)
    _copy_dat(output_dir, xdir)
    cfg = json.loads((PROJECT / "fixtures/xray-base.json").read_text(encoding="utf-8"))
    cfg["routing"] = json.loads((output_dir / "xray/routing.json").read_text(encoding="utf-8"))
    (xdir / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    env = dict(os.environ, XRAY_LOCATION_ASSET=str(xdir))
    return _run("xray", [binary, "run", "-test", "-c", str(xdir / "config.json")], xdir, env)


def validate_mihomo(output_dir, binary, work):
    if not shutil.which(binary):
        print(f"[SKIP] mihomo: binary not found: {binary}")
        return None
    mdir = work / "mihomo"
    mdir.mkdir(parents=True, exist_ok=True)
    full = output_dir / "mihomo" / "config.yaml"
    if full.exists():
        # Run with cwd=output/mihomo so the relative ./rules/*.mrs
        # provider paths resolve the way a real user run does.
        return _run("mihomo", [binary, "-t", "-f", "config.yaml"], output_dir / "mihomo")
    shutil.copytree(output_dir / "mihomo/rules", mdir / "rules", dirs_exist_ok=True)
    for name in ("geosite.dat", "geoip.dat"):
        shutil.copy2(output_dir / "mihomo" / name, mdir / name)
    base = (PROJECT / "fixtures/mihomo-base.yaml").read_text(encoding="utf-8")
    gen = (output_dir / "mihomo/rules.yaml").read_text(encoding="utf-8")
    (mdir / "config.yaml").write_text(base + "\n" + gen, encoding="utf-8")
    return _run("mihomo", [binary, "-t", "-f", str(mdir / "config.yaml")], mdir)


def validate_singbox(output_dir, binary, work):
    if not shutil.which(binary):
        print(f"[SKIP] sing-box: binary not found: {binary}")
        return None
    sdir = work / "sing-box"
    sdir.mkdir(parents=True, exist_ok=True)
    full = output_dir / "sing-box" / "config.json"
    if full.exists():
        return _run("sing-box", [binary, "check", "-c", "config.json"], output_dir / "sing-box")
    shutil.copytree(output_dir / "sing-box/rules", sdir / "rules", dirs_exist_ok=True)
    cfg = json.loads((PROJECT / "fixtures/sing-box-base.json").read_text(encoding="utf-8"))
    cfg["route"] = json.loads((output_dir / "sing-box/route.json").read_text(encoding="utf-8"))["route"]
    (sdir / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return _run("sing-box", [binary, "check", "-c", str(sdir / "config.json")], sdir)


def main():
    parser = argparse.ArgumentParser(description="Validate generated outputs with real client binaries")
    parser.add_argument("--output", default="output")
    parser.add_argument("--xray-bin", default="xray")
    parser.add_argument("--mihomo-bin", default="mihomo")
    parser.add_argument("--sing-box-bin", default="sing-box")
    parser.add_argument("--skip", default="", help="Comma-separated clients to skip")
    args = parser.parse_args()
    output_dir = PROJECT / args.output
    for required in ("xray/routing.json", "mihomo/rules.yaml", "sing-box/route.json"):
        if not (output_dir / required).exists():
            raise SystemExit(f"Missing {required}; run `python main.py --compile-binaries` first")
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}
    # Absolute: the clients run with cwd=work/<client>, so a relative
    # config path would resolve against that directory and not exist.
    work = (PROJECT / "output-validation").resolve()
    if work.exists():
        shutil.rmtree(work)
    results = {}
    if "xray" not in skip:
        results["xray"] = validate_xray(output_dir, args.xray_bin, work)
    if "mihomo" not in skip:
        results["mihomo"] = validate_mihomo(output_dir, args.mihomo_bin, work)
    if "sing-box" not in skip:
        results["sing-box"] = validate_singbox(output_dir, args.sing_box_bin, work)
    checked = {k: v for k, v in results.items() if v is not None}
    if checked and not all(checked.values()):
        raise SystemExit(f"Validation failed: {checked}")
    print(f"Validation passed for: {', '.join(checked) or 'none (all skipped)'}")


if __name__ == "__main__":
    main()
