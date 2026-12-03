"""Install the official small Russian Vosk model only if it is missing."""
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

NAME = 'vosk-model-small-ru-0.22'
URL = 'https://alphacephei.com/vosk/models/' + NAME + '.zip'
ROOT = Path(__file__).resolve().parent / 'models'
DEST = ROOT / NAME


def valid(path):
    return all((path / name).is_file() for name in ('am/final.mdl', 'conf/model.conf', 'graph/HCLr.fst', 'graph/Gr.fst'))


def main():
    if valid(DEST):
        print('Russian Vosk model already installed.')
        return
    ROOT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='vosk-', dir=ROOT) as temp:
        temp = Path(temp)
        archive = temp / 'model.zip'
        print('Downloading Russian Vosk model from', URL, flush=True)
        with urlopen(URL, timeout=60) as response, archive.open('wb') as output:
            shutil.copyfileobj(response, output)
        with ZipFile(archive) as source:
            for member in source.infolist():
                target = (temp / member.filename).resolve()
                if not target.is_relative_to(temp.resolve()):
                    raise ValueError('Unsafe archive entry')
            source.extractall(temp)
        model = temp / NAME
        if not valid(model):
            raise RuntimeError('Downloaded archive does not contain a complete model')
        if DEST.exists():
            raise RuntimeError(f'Incomplete model exists at {DEST}. Rename or remove that folder and run Setup again.')
        model.rename(DEST)
    print('Russian speech recognition model installed.')


if __name__ == '__main__':
    main()
