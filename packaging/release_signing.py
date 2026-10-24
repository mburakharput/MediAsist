"""Offline release signing. The private key stays on the publisher's computer and never enters Git, Actions or the app.

  python packaging/release_signing.py keygen --key-file C:\\path\\outside\\repo\\release.key
  python packaging/release_signing.py sign --key-file ... --installer MediAsist-1.2.3-Setup-x64.exe --app MediAsist --tag-prefix MediAsist-v
"""
import argparse,getpass,hashlib,json,os,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'uygulama'))
import update_signature as ed

def _expand(seed):
    h=hashlib.sha512(seed).digest();a=bytearray(h[:32]);a[0]&=248;a[31]&=127;a[31]|=64
    return int.from_bytes(a,'little'),h[32:]

def public_key(seed):
    return ed.compress(ed.multiply(_expand(seed)[0],ed.BASE))

def sign(seed,message):
    a,prefix=_expand(seed);key=public_key(seed)
    r=int.from_bytes(hashlib.sha512(prefix+message).digest(),'little')%ed.Q;point=ed.compress(ed.multiply(r,ed.BASE))
    k=int.from_bytes(hashlib.sha512(point+key+message).digest(),'little')%ed.Q
    return point+((r+k*a)%ed.Q).to_bytes(32,'little')

def read_seed(path):
    seed=bytes.fromhex(Path(path).read_text(encoding='ascii').strip())
    if len(seed)!=32:raise SystemExit('Invalid private key file.')
    return seed

def keygen(path):
    path=Path(path).resolve()
    if ROOT in path.parents:raise SystemExit('Refusing to store the private key inside the repository.')
    path.parent.mkdir(parents=True,exist_ok=True)
    seed=os.urandom(32)
    with path.open('x',encoding='ascii') as output:output.write(seed.hex()+'\n')
    if os.name=='nt':subprocess.run(['icacls',str(path),'/inheritance:r','/grant:r',os.environ['USERDOMAIN']+'\\'+getpass.getuser()+':(R)'],check=True,capture_output=True)
    return public_key(seed)

def manifest_for(installer,app,tag_prefix):
    installer=Path(installer);prefix=f'{app}-';suffix='-Setup-x64.exe'
    if not (installer.name.startswith(prefix) and installer.name.endswith(suffix)):raise SystemExit('Unexpected installer name.')
    version=installer.name[len(prefix):-len(suffix)];data=installer.read_bytes()
    return json.dumps({'schema':1,'app':app,'version':version,'tag':tag_prefix+version,'name':installer.name,'size':len(data),'sha256':hashlib.sha256(data).hexdigest()},indent=2,sort_keys=True).encode('ascii')+b'\n'

def sign_release(key_file,installer,app,tag_prefix):
    seed=read_seed(key_file);manifest=manifest_for(installer,app,tag_prefix);installer=Path(installer)
    version=json.loads(manifest)['version'];base=installer.with_name(f'{app}-{version}-manifest.json')
    signature=sign(seed,manifest)
    if not ed.verify(public_key(seed),manifest,signature):raise SystemExit('Self-check failed; nothing written.')
    base.write_bytes(manifest);base.with_name(base.name+'.sig').write_text(signature.hex()+'\n',encoding='ascii')
    return base,base.with_name(base.name+'.sig')

def main(argv=None):
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='command',required=True)
    k=sub.add_parser('keygen');k.add_argument('--key-file',required=True)
    s=sub.add_parser('sign')
    for name in ('key-file','installer','app','tag-prefix'):s.add_argument('--'+name,required=True)
    args=parser.parse_args(argv)
    if args.command=='keygen':print('Public key (put in release-config.json):',keygen(args.key_file).hex())
    else:
        for path in sign_release(args.key_file,args.installer,args.app,args.tag_prefix):print(path)

if __name__=='__main__':main()
