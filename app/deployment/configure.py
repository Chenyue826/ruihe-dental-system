import argparse,os,re,secrets
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--domain',required=True)
a=p.parse_args();domain=a.domain.lower()
if len(domain)>253 or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',domain):p.error('Use a domain name without https://, port or path.')
fd=os.open(Path(__file__).resolve().parent/'.env',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as f:f.write('SITE_DOMAIN='+domain+'\nADC_DEMO_PASSWORD='+secrets.token_urlsafe(24)+'\n')
print('Created private deployment/.env. Existing files are never overwritten.')
