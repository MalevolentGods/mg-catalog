import io, json, tempfile, unittest, zipfile
from pathlib import Path
from plugins import REGISTRY, build, validate

class Packaging(unittest.TestCase):
    def test_single_file_and_integrity(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            source=root/'input.zip'
            data=bytearray(128)
            data[:2]=b'MZ'
            data[60]=80
            data[80:86]=b'PE\0\0\x64\x86'
            with zipfile.ZipFile(source,'w') as z:
                z.writestr('Cumulus.vst3',data)
            out=root/'mg-cumulus-v1.0.0-windows.zip'
            row,_=build(REGISTRY['cumulus'],source,out,False,b'notice')
            validate('cumulus','v1.0.0',row,False,out.read_bytes())
            with self.assertRaises(ValueError):
                validate('cumulus','v1.0.0',row,False,out.read_bytes()+b'x')
            row['inventory']='{}'
            with self.assertRaises((ValueError,KeyError)):
                validate('cumulus','v1.0.0',row,False,out.read_bytes())

    def test_path_escape(self):
        with tempfile.TemporaryDirectory() as td:
            src=Path(td)/'input.zip'
            with zipfile.ZipFile(src,'w') as z:
                z.writestr('Lattice.vst3/../outside',b'x')
            with self.assertRaises(ValueError):
                build(REGISTRY['lattice'],src,Path(td)/'output.zip',True,b'notice')
