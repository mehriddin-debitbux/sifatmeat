"""Базанинг заҳира нусхасини (backup) zaxira папкасига олади."""
import datetime as dt
import glob
import os
import subprocess

import db


def find_pg_dump():
    for pattern in (r"C:\Program Files\PostgreSQL\*\bin\pg_dump.exe", r"C:\Program Files (x86)\PostgreSQL\*\bin\pg_dump.exe"):
        found = sorted(glob.glob(pattern))
        if found:
            return found[-1]
    return "pg_dump"


if __name__ == "__main__":
    c = db.cfg()["postgres"]
    out_dir = os.path.join(db.BASE, "zaxira")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"kuy_optom_{dt.datetime.now():%Y-%m-%d_%H-%M}.backup")
    env = dict(os.environ, PGPASSWORD=c.get("password", ""))
    cmd = [find_pg_dump(), "-h", c.get("host", "localhost"), "-p", c.get("port", "5432"), "-U", c.get("user", "postgres"),
           "-F", "c", "-f", out, c.get("dbname", "kuy_optom")]
    r = subprocess.run(cmd, env=env)
    if r.returncode == 0:
        print("Zaxira olindi:", out)
        old = sorted(glob.glob(os.path.join(out_dir, "*.backup")))[:-30]   # охирги 30 таси сақланади
        for f in old:
            os.remove(f)
    else:
        print("Zaxira olishda xato.")
