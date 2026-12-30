# Collects technical facts about an installed copy of The Hundred Line, for building the mod.
# Read-only for the game: it writes a single zip next to this script and sends nothing anywhere.
# The zip holds file names and code labels, which can hint at the story: best not to open it.
param([string]$Game = "")
$ErrorActionPreference = "Stop"
$name = "The Hundred Line -Last Defense Academy-"

function Find-Game {
    $roots = @()
    foreach ($k in "HKCU:\Software\Valve\Steam", "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam") {
        $p = Get-ItemProperty $k -ErrorAction SilentlyContinue
        if ($p.SteamPath) { $roots += $p.SteamPath }
        if ($p.InstallPath) { $roots += $p.InstallPath }
    }
    foreach ($r in @($roots)) {
        $vdf = "$r/steamapps/libraryfolders.vdf"
        if (Test-Path -LiteralPath $vdf) {
            foreach ($m in [regex]::Matches((Get-Content -LiteralPath $vdf -Raw), '"path"\s+"([^"]+)"')) {
                $roots += $m.Groups[1].Value.Replace('\\', '\')
            }
        }
    }
    foreach ($r in $roots) {
        $g = "$r/steamapps/common/$name"
        if (Test-Path -LiteralPath $g) { return $g }
    }
}

if (-not $Game) { $Game = Find-Game }
if (-not $Game -or -not (Test-Path -LiteralPath $Game)) {
    Write-Host "Could not find the game. In Steam: right-click it > Manage > Browse local files,"
    Write-Host "copy that folder's path, then run:  probe.cmd -Game `"PATH`""
    exit 1
}
$Game = (Resolve-Path -LiteralPath $Game).ProviderPath
Write-Host "Game found. Reading (this can take a few minutes)..."

# Compiled helper: plain PowerShell is far too slow to scan files this size.
Add-Type -TypeDefinition @'
using System; using System.IO; using System.Text; using System.Collections.Generic;
public static class ThlScan {
    // Unique printable ASCII runs in the first `limit` bytes of a file.
    public static List<string> Strings(string path, long limit, int min) {
        var seen = new HashSet<string>(); var list = new List<string>(); var sb = new StringBuilder();
        using (var f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite)) {
            var buf = new byte[1 << 20]; long left = limit; int n;
            while (left > 0 && (n = f.Read(buf, 0, (int)Math.Min(buf.Length, left))) > 0) {
                left -= n;
                for (int i = 0; i < n; i++) {
                    byte b = buf[i];
                    if (b >= 32 && b < 127) { if (sb.Length < 300) sb.Append((char)b); }
                    else { if (sb.Length >= min) { var s = sb.ToString(); if (seen.Add(s)) list.Add(s); } sb.Length = 0; }
                }
            }
            if (sb.Length >= min) { var s = sb.ToString(); if (seen.Add(s)) list.Add(s); }
        }
        return list;
    }
    // Section names, sizes and entropy: near 8.0 means the code is encrypted on disk.
    public static List<string> Sections(string path) {
        var o = new List<string>(); var d = File.ReadAllBytes(path);
        if (d.Length < 64 || d[0] != 'M' || d[1] != 'Z') { o.Add("not a PE file"); return o; }
        int pe = BitConverter.ToInt32(d, 60), n = BitConverter.ToUInt16(d, pe + 6);
        int t = pe + 24 + BitConverter.ToUInt16(d, pe + 20);
        o.Add("machine " + BitConverter.ToUInt16(d, pe + 4).ToString("x") + " timestamp " + BitConverter.ToUInt32(d, pe + 8).ToString("x"));
        for (int i = 0; i < n; i++, t += 40) {
            uint size = BitConverter.ToUInt32(d, t + 16), at = BitConverter.ToUInt32(d, t + 20);
            var c = new long[256]; long tot = 0;
            for (long j = at; j < (long)at + size && j < d.Length; j++) { c[d[j]]++; tot++; }
            double h = 0; foreach (var x in c) if (x > 0) { double p = (double)x / tot; h -= p * Math.Log(p, 2); }
            o.Add(Encoding.ASCII.GetString(d, t, 8).TrimEnd('\0') + " rva " + BitConverter.ToUInt32(d, t + 12).ToString("x")
                + " size " + size.ToString("x") + " entropy " + h.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture));
        }
        return o;
    }
}
'@

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("thlprobe_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $tmp | Out-Null
function Save($file, $lines) { [IO.File]::WriteAllLines((Join-Path $tmp $file), [string[]]@($lines)) }

try {
    $all = @(Get-ChildItem -LiteralPath $Game -Recurse -File -Force)
    # Paths relative to the game folder, so the report carries no user name.
    Save "files.txt" ($all | ForEach-Object { "$($_.Length)`t$($_.FullName.Substring($Game.Length))" })

    $i = 0
    foreach ($f in $all | Where-Object { $_.Extension -in ".exe", ".dll" }) {
        $i++
        $info = @($f.FullName.Substring($Game.Length), "sha256 $((Get-FileHash -LiteralPath $f.FullName).Hash)",
                  "version $($f.VersionInfo.FileVersion)") + [ThlScan]::Sections($f.FullName)
        Save ("bin{0:00}_info.txt" -f $i) $info
        if ($f.Extension -eq ".exe") {
            # Only code labels: class names, script engine, and gameplay identifiers.
            $keep = '^\.\?A|lua|squirrel|\.nut|python|battle|skill|weapon|reward|shop|grade|party|player|' +
                    'enemy|turn|wave|save|script|param|\.mbe|\.mvgl|\.pdb|steam'
            Save ("bin{0:00}_labels.txt" -f $i) ([ThlScan]::Strings($f.FullName, [long]::MaxValue, 5) |
                Where-Object { $_ -match $keep })
        }
    }
    # Archives keep their table of file names near the start. Language archives (text/voice) are skipped.
    foreach ($f in $all | Where-Object { $_.Extension -eq ".mvgl" -and $_.Name -notmatch 'text|voice' }) {
        Save ($f.Name + ".names.txt") ([ThlScan]::Strings($f.FullName, 16MB, 6) |
            Where-Object { $_ -match '^[\w\-./\\ ]+$' -and $_ -match '[_./\\]' })
        $b = New-Object byte[] 256
        $s = [IO.File]::Open($f.FullName, "Open", "Read", "ReadWrite")
        try { [void]$s.Read($b, 0, 256) } finally { $s.Dispose() }
        Save ($f.Name + ".head.txt") ([BitConverter]::ToString($b))
    }
    $zip = Join-Path $PSScriptRoot "thl-probe.zip"
    if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($tmp, $zip)
    Write-Host "Done: $zip"
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force
}
