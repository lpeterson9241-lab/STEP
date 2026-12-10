"""Pure sweep input parsing and collision-safe automatic output folders."""
import csv, math, re, tempfile
from datetime import datetime
from pathlib import Path


def parse_list(text, choices=None):
    # Numeric input supports commas, semicolons and pasted newline lists.
    # Category input uses CSV quoting for names containing commas.
    if choices is None:
        tokens=re.split(r'[,;\n]',text.strip().replace('\r\n','\n'))
    else:
        tokens=next(csv.reader([text],skipinitialspace=True,strict=True),[])
    tokens=[t.strip() for t in tokens]
    if not tokens or any(not t for t in tokens):raise ValueError('Enter a nonempty list without trailing separators')
    if len(tokens)>1000:raise ValueError('At most 1000 values per axis')
    if choices is not None:
        if any(t not in choices for t in tokens):raise ValueError('Unknown material/profile; choices: '+', '.join(choices))
        return tokens
    try:values=[float(t.replace('−','-')) for t in tokens]
    except ValueError:raise ValueError('Use numbers separated by commas, e.g. 0.55, 0.65, 0.85') from None
    if not all(math.isfinite(v) for v in values):raise ValueError('All values must be finite')
    return values


def default_output_root():
    return Path(__file__).resolve().parent.parent/'outputs'


def new_output_folder(project_name,root=None,kind='sweep'):
    root=Path(root).expanduser().resolve() if root is not None else default_output_root()
    root.mkdir(parents=True,exist_ok=True)
    slug=re.sub(r'[^a-zA-Z0-9_-]+','_',str(project_name)).strip('_')[:48] or 'project'
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S')
    return Path(tempfile.mkdtemp(prefix=f'{kind}_{slug}_{stamp}_',dir=root))
