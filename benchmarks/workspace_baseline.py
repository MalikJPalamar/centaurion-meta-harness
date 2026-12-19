"""Synthetic workspace restoration benchmark; no external services."""
import subprocess, tempfile, pathlib, json, hashlib
def git(p,*args, data=None):
    return subprocess.run(["git","-C",str(p),*args],input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True).stdout
def run():
    with tempfile.TemporaryDirectory() as d:
        a=pathlib.Path(d)/"source"; b=pathlib.Path(d)/"target"
        a.mkdir()
        git(a,"init"); git(a,"config","user.email","fixture@example.invalid"); git(a,"config","user.name","Fixture")
        (a/"tracked.txt").write_text("base\n")
        git(a,"add","."); git(a,"commit","-m","base")
        (a/"tracked.txt").write_text("staged\n"); git(a,"add",".")
        (a/"tracked.txt").write_text("unstaged\n")
        (a/"untracked.txt").write_text("fixture\n")
        staged=git(a,"diff","--cached","--binary"); unstaged=git(a,"diff","--binary")
        git(a,"clone",str(a),str(b))
        git(b,"apply","--index","-",data=staged); git(b,"apply","-",data=unstaged)
        (b/"untracked.txt").write_bytes((a/"untracked.txt").read_bytes())
        checks={"base":git(a,"rev-parse","HEAD")==git(b,"rev-parse","HEAD"),"staged":staged==git(b,"diff","--cached","--binary"),"unstaged":unstaged==git(b,"diff","--binary"),"tracked":(a/"tracked.txt").read_bytes()==(b/"tracked.txt").read_bytes(),"untracked":(a/"untracked.txt").read_bytes()==(b/"untracked.txt").read_bytes(),"status":git(a,"status","--porcelain")==git(b,"status","--porcelain")}
        print(json.dumps({"scenario":"T01","scope":"single-machine synthetic fixture","checks":checks,"passed":all(checks.values())},indent=2))
        assert all(checks.values())
if __name__=="__main__": run()
