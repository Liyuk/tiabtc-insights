import json,glob,os,collections
os.chdir('/workspace/tiabtc-dataset')
print(os.listdir('raw/tiabtc/index'))
for y in ['2024','2025','2026']:
    print(y, len(glob.glob(f'raw/tiabtc/{y}/*_meta.json')), len(os.listdir(f'raw/tiabtc/{y}')))
print('texts', len(glob.glob('raw/tiabtc/text/*.txt')))
idx=None
for f in glob.glob('raw/tiabtc/index/*'):
    print(f, os.path.getsize(f))
