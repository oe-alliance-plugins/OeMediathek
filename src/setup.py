from re import search
from setuptools import setup
import setup_translate

pkg = 'Extensions.OeMediathek'
with open('OeMediathek/__init__.py', encoding='utf-8') as f:
    version = search(r'__version__ = "([^"]+)"', f.read()).group(1)  # The version is only kept there.

setup(name='enigma2-plugin-extensions-oemediathek',
       version=version,
       description='Enigma2-Plugin zum Streamen der öffentlich-rechtlichen Mediatheken',
       package_dir={pkg: 'OeMediathek'},
       packages=[pkg],
       package_data={pkg: ['logos/*.png', '*.png', '*.mp4', '*.json', 'meta.xml']},
       cmdclass=setup_translate.cmdclass,  # for translation
      )
