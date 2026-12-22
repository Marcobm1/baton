<#
Makes the key that signs the Android app, once, and gives it to GitHub Actions.

Android only puts a new version over the old one when both are signed with the same key. So the key is yours, there is one,
and it has to outlive this computer: keep a copy of its folder somewhere else (a password manager, an external disk).
If it is lost, the app has to be removed from the phone and installed again; nothing in Huo is lost by that.

    powershell -ExecutionPolicy Bypass -File apps\android\make-key.ps1

  -Folder   where the key stays, outside the repository (default: huo-android-key in your user folder)
  -Repo     the repository whose secrets get it

Run it again and it makes no other key: it sends the one there is, for example after deleting the secrets by mistake.
Nothing secret is written on the screen.
#>
param(
    [string]$Folder = (Join-Path $env:USERPROFILE "huo-android-key"),
    [string]$Repo = "Marcobm1/baton"
)

$ErrorActionPreference = "Stop"
# What is sent to another program goes as plain letters, without the mark that some versions put before them.
$OutputEncoding = New-Object System.Text.ASCIIEncoding

function Stop-WithReason([string]$Reason) {
    Write-Host $Reason -ForegroundColor Red
    exit 1
}

# Windows PowerShell takes whatever a program says on its error channel for a failure. Here only its number counts.
function Invoke-Quietly([scriptblock]$Run) {
    $ErrorActionPreference = "Continue"
    & $Run 2>$null
}

function Find-Keytool {
    $places = @()
    if ($env:JAVA_HOME) { $places += Join-Path $env:JAVA_HOME "bin\keytool.exe" }
    $java = Get-Command java.exe -ErrorAction SilentlyContinue
    if ($java) { $places += Join-Path (Split-Path $java.Source) "keytool.exe" }
    foreach ($root in "$env:ProgramFiles\Eclipse Adoptium", "$env:ProgramFiles\Java", "$env:ProgramFiles\Microsoft") {
        if (Test-Path $root) { $places += Get-ChildItem $root -Directory | Sort-Object Name -Descending | ForEach-Object { Join-Path $_.FullName "bin\keytool.exe" } }
    }
    $places | Where-Object { Test-Path $_ } | Select-Object -First 1
}

$keytool = Find-Keytool
if (-not $keytool) { Stop-WithReason "Java is missing (its keytool makes the key). Install it and run this again:  winget install EclipseAdoptium.Temurin.17.JRE" }
if (-not (Get-Command gh.exe -ErrorAction SilentlyContinue)) { Stop-WithReason "GitHub's command line is missing:  winget install GitHub.cli" }
Invoke-Quietly { gh auth status --hostname github.com } | Out-Null
if ($LASTEXITCODE -ne 0) { Stop-WithReason "Nobody is signed in to GitHub here. Run:  gh auth login" }

$inside = $null
if (Test-Path (Split-Path $Folder)) { $inside = Invoke-Quietly { git -C (Split-Path $Folder) rev-parse --show-toplevel } }
if ($inside) { Stop-WithReason "$Folder is inside a repository ($inside). A key never goes in one: choose another -Folder." }

$key = Join-Path $Folder "huo-android.p12"
$word = Join-Path $Folder "huo-android-password.txt"

if ((Test-Path $key) -and -not (Test-Path $word)) { Stop-WithReason "The key is in $Folder but its password is not. Bring both back from your copy." }

if (-not (Test-Path $key)) {
    New-Item -ItemType Directory -Force $Folder | Out-Null
    # Only you can open the folder: what is put in it takes the same rule.
    & icacls $Folder /inheritance:r /grant:r "${env:USERDOMAIN}\${env:USERNAME}:(OI)(CI)F" | Out-Null
    if ($LASTEXITCODE -ne 0) { Stop-WithReason "The folder could not be closed to other users of this computer." }

    $bytes = New-Object byte[] 32
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($bytes)
    $random.Dispose()
    $password = [Convert]::ToBase64String($bytes).Replace("+", "-").Replace("/", "_").TrimEnd("=")
    [System.IO.File]::WriteAllText($word, $password)

    # The password goes by the environment of this window, so it is in no command line.
    $env:HUO_KEY_PASSWORD = $password
    try {
        Invoke-Quietly { & $keytool -genkeypair -keystore $key -storetype PKCS12 -alias huo -keyalg RSA -keysize 4096 -validity 36500 -dname "CN=Huo" -storepass:env HUO_KEY_PASSWORD }
        $made = $LASTEXITCODE
    } finally {
        Remove-Item Env:\HUO_KEY_PASSWORD
    }
    if ($made -ne 0 -or -not (Test-Path $key)) { Stop-WithReason "keytool could not make the key (its number: $made)." }
    Write-Host "The key is made: $key"
} else {
    Write-Host "There is a key already, and it stays: $key"
}

$sealed = [Convert]::ToBase64String([System.IO.File]::ReadAllBytes($key))
Invoke-Quietly { $sealed | gh secret set ANDROID_KEYSTORE --repo $Repo }
if ($LASTEXITCODE -ne 0) { Stop-WithReason "GitHub did not take the key. It is safe in $Folder; run this again." }
$password = [System.IO.File]::ReadAllText($word)
Invoke-Quietly { $password | gh secret set ANDROID_KEYSTORE_PASSWORD --repo $Repo }
if ($LASTEXITCODE -ne 0) { Stop-WithReason "GitHub did not take the password. Run this again." }

Write-Host ""
Write-Host "GitHub has them. Two things are left:"
Write-Host "  1. Copy the folder $Folder to another place (without it no update installs over the app)."
Write-Host "  2. Make the first release:  gh workflow run android --repo $Repo"
