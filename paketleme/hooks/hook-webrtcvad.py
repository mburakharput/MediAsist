"""The binary wheel supplies webrtcvad; preserve its distribution metadata."""
from PyInstaller.utils.hooks import copy_metadata

datas = copy_metadata('webrtcvad-wheels')
hiddenimports = ['_webrtcvad']
