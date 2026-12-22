; What the app writes in the registry by itself goes with it: the huo:// addresses and "start with
; Windows". Not in an update, which runs the old uninstaller too.
!macro customUnInstall
  ${ifNot} ${isUpdated}
    DeleteRegKey HKCU "Software\Classes\huo"
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Huo"
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run" "Huo"
  ${endIf}
!macroend
