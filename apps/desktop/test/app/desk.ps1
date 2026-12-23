# What only Windows can say about a window, for the tests.
#   desk.ps1 shot <file.png>            a picture of the whole screen
#   desk.ps1 hit <hwnd> <x> <y>         what is at that point of the screen: 1 page, 2 where it is held by
#   desk.ps1 toasts <app id>            the titles of its notices in the notification centre
param([string]$what, [string]$one, [int]$x, [int]$y)
$ErrorActionPreference = "Stop"
Add-Type @"
using System; using System.Runtime.InteropServices;
public static class Desk {
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr window, uint message, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
[void][Desk]::SetProcessDPIAware()
if ($what -eq "shot") {
  Add-Type -AssemblyName System.Windows.Forms, System.Drawing
  $area = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $picture = New-Object System.Drawing.Bitmap $area.Width, $area.Height
  $ink = [System.Drawing.Graphics]::FromImage($picture)
  $ink.CopyFromScreen($area.Location, [System.Drawing.Point]::Empty, $area.Size)
  $picture.Save($one, [System.Drawing.Imaging.ImageFormat]::Png)
} elseif ($what -eq "hit") {
  [Desk]::SendMessage([IntPtr][long]$one, 0x84, [IntPtr]::Zero, [IntPtr](($y -shl 16) -bor ($x -band 0xffff))).ToInt64()
} elseif ($what -eq "toasts") {
  [void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
  foreach ($toast in [Windows.UI.Notifications.ToastNotificationManager]::History.GetHistory($one)) {
    $toast.Content.GetElementsByTagName("text").Item(0).InnerText
  }
}
