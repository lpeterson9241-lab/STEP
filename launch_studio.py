"""Install requirements when necessary, then launch using this interpreter."""
import argparse
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import sys


def dependency_key(root, cad=False):
    digest=hashlib.sha256()
    digest.update(str(Path(sys.executable).resolve()).encode())
    digest.update(sys.version.encode())
    for filename in ['requirements.txt']+(['requirements-cad.txt'] if cad else []):
        digest.update(filename.encode());digest.update((root/filename).read_bytes())
    return digest.hexdigest()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--cad',action='store_true')
    parser.add_argument('--repair',action='store_true',help='Force dependency installation/check')
    args=parser.parse_args()
    root=Path(__file__).resolve().parent
    stamp=Path(sys.prefix)/('.oss_cad_dependencies' if args.cad else '.oss_dependencies')
    key=dependency_key(root,args.cad)
    modules=['PySide6','numpy','matplotlib','scipy','h5py','trimesh']+(['cadquery'] if args.cad else [])
    ready=all(importlib.util.find_spec(name) is not None for name in modules)
    if args.repair or not ready or not stamp.exists() or stamp.read_text().strip()!=key:
        print('Checking/installing dependencies (first launch or changed requirements)…',flush=True)
        subprocess.check_call([sys.executable,'-m','pip','install','-r',str(root/('requirements-cad.txt' if args.cad else 'requirements.txt'))],cwd=root)
        stamp.write_text(key+'\n')
        if args.cad:(Path(sys.prefix)/'.oss_dependencies').write_text(dependency_key(root,False)+'\n')
    else:
        print('Dependencies unchanged; skipping pip.',flush=True)
    print('Opening Optical Satellite Studio…',flush=True)
    return subprocess.call([sys.executable,'-m','optical_studio'],cwd=root)

if __name__=='__main__':raise SystemExit(main())
