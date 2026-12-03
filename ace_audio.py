"""Convert RIFF PCM/IEEE float WAV to portable PCM16 without extra packages."""
from pathlib import Path
import array, math, os, shutil, struct, sys, tempfile, wave

LIMIT=512*1024*1024

def inspect(path):
    try:
        p=Path(path); size=p.stat().st_size
        if size<44 or size>LIMIT:raise ValueError('WAV is empty, too short or too large')
        with p.open('rb') as f:
            h=f.read(12)
            if h[:4]!=b'RIFF' or h[8:12]!=b'WAVE':raise ValueError('Not a RIFF WAV file')
            end=8+struct.unpack_from('<I',h,4)[0]
            if end>size:raise ValueError('Truncated WAV container')
            fmt=None; data=None
            while f.tell()+8<=end:
                tag,n=struct.unpack('<4sI',f.read(8));pos=f.tell()
                if pos+n>end:raise ValueError('Truncated WAV chunk')
                if tag==b'fmt ':
                    if n<16 or n>65536:raise ValueError('Invalid WAV format chunk')
                    fmt=f.read(n)
                elif tag==b'data' and data is None:data=(pos,n)
                f.seek(pos+n+(n%2))
            if fmt is None or data is None:raise ValueError('Missing WAV format/data')
            code,ch,rate,br,align,bits=struct.unpack_from('<HHIIHH',fmt)
            plain=code==1
            if code==65534:
                if len(fmt)<40 or fmt[26:40]!=bytes.fromhex('000000001000800000aa00389b71'):
                    raise ValueError('Unsupported extensible WAV subtype')
                code=struct.unpack_from('<H',fmt,24)[0]
            if ch not in (1,2) or not 8000<=rate<=384000 or bits not in (8,16,24,32,64) or align!=ch*(bits//8):raise ValueError('Unsupported WAV channel/bit-depth layout')
            if not ((code==1 and bits in (8,16,24,32)) or (code==3 and bits in (32,64))):raise ValueError('Unsupported WAV codec')
            if not data[1] or data[1]%align:raise ValueError('Incomplete WAV frames')
            return code,ch,rate,bits,align,data,plain
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ace_audio.inspect', _ul2_error)
        raise

def pcm16(src,dst):
    try:
        code,ch,rate,bits,align,(offset,n),_=inspect(src)
        width=bits//8
        with Path(src).open('rb') as f,wave.open(str(dst),'wb') as w:
            f.seek(offset);w.setparams((ch,2,rate,0,'NONE',''));remaining=n
            while remaining:
                raw=f.read(min(remaining,65536*align));remaining-=len(raw)
                if not raw:raise ValueError('Truncated WAV samples')
                if code==1 and bits==16:out=raw
                else:
                    if code==3:
                        samples=array.array('f' if bits==32 else 'd');samples.frombytes(raw)
                        if sys.byteorder!='little':samples.byteswap()
                        vals=(max(-32768,min(32767,round(max(-1.0,min(1.0,x))*32768))) if math.isfinite(x) else 0 for x in samples)
                    elif bits==8:vals=((x-128)<<8 for x in raw)
                    elif bits==24:vals=(int.from_bytes(raw[i:i+3],'little',signed=True)>>8 for i in range(0,len(raw),3))
                    else:
                        samples=array.array('i');samples.frombytes(raw)
                        if sys.byteorder!='little':samples.byteswap()
                        vals=(x>>16 for x in samples)
                    a=array.array('h',vals)
                    if sys.byteorder!='little':a.byteswap()
                    out=a.tobytes()
                w.writeframesraw(out)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ace_audio.pcm16', _ul2_error)
        raise

def duration(path):
    try:
        _,_,rate,_,align,(_,n),_=inspect(path)
        return n/align/rate
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ace_audio.duration', _ul2_error)
        raise

def normalize(path, fallback=None):
    """Preserve original bytes for any conversion, then atomically replace mix.wav."""
    try:
        p=Path(path)
        if p.is_symlink() or not p.is_file():raise ValueError('Missing or unsafe audio file: '+str(p))
        if not 0<p.stat().st_size<=LIMIT:raise ValueError('Invalid audio size')
        try:
            code,ch,rate,bits,align,data,plain=inspect(p)
            if code==1 and plain and bits==16:return duration(p)
        except ValueError:
            if fallback is None:raise
        fd,tmp=tempfile.mkstemp(prefix='.pcm-',suffix='.wav',dir=p.parent);os.close(fd);t=Path(tmp)
        try:
            try:pcm16(p,t)
            except ValueError:
                if fallback is None:raise
                fallback(p,t)
            code,ch,rate,bits,align,data,plain=inspect(t)
            if code!=1 or bits!=16 or not plain:raise ValueError('Decoder did not produce PCM16 WAV')
            backup=p.with_name(p.stem+'.original'+p.suffix)
            idx=1
            while backup.exists():
                backup=p.with_name(p.stem+'.original-'+str(idx)+p.suffix);idx+=1
            with p.open('rb') as src,backup.open('xb') as dst:shutil.copyfileobj(src,dst)
            os.replace(t,p)
            return duration(p)
        finally:t.unlink(missing_ok=True)
    except Exception as _ul2_error:
        from ultron_tools.failures import note as _ul2_note
        _ul2_note('ace_audio.normalize', _ul2_error)
        raise
