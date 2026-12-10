# Windows installer fixtures

`briefcase-0.4.8.wxs` is the WiX template of the Windows app of Briefcase
0.4.8, copied unchanged from the `v0.4.8` branch of
[beeware/briefcase-windows-app-template](https://github.com/beeware/briefcase-windows-app-template)
under its BSD 3-Clause licence. `tests/test_scripts_prepare_windows_bundle.py`
checks that `scripts/prepare_windows_bundle.py` removes its
`InstallFolderPermissions` component (#118).
