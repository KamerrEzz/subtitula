param(
    [Parameter(Mandatory)][ValidateSet('Add', 'Remove')][string]$Action,
    [Parameter(Mandatory)][string]$Dir,
    [string]$KeyPath = 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment'
)

# [Environment]::SetEnvironmentVariable expands %VARS% and rewrites the value as REG_SZ, which
# degrades the machine PATH; NSIS string functions truncate at 1024 chars. So edit the raw
# value here and write it back as REG_EXPAND_SZ.
$ErrorActionPreference = 'Stop'

function Normalize([string]$entry) { $entry.Trim().TrimEnd('\').ToLowerInvariant() }

try {
    $current = (Get-Item -LiteralPath $KeyPath).GetValue('Path', '', 'DoNotExpandEnvironmentNames')
    $entries = @($current -split ';' | Where-Object { $_.Trim() -ne '' })
    $target = Normalize $Dir
    $present = @($entries | Where-Object { (Normalize $_) -eq $target }).Count -gt 0

    if ($Action -eq 'Add') {
        if ($present) { exit 0 }
        $entries += $Dir.TrimEnd('\')
    } else {
        if (-not $present) { exit 0 }
        $entries = @($entries | Where-Object { (Normalize $_) -ne $target })
    }

    Set-ItemProperty -LiteralPath $KeyPath -Name 'Path' -Value ($entries -join ';') -Type ExpandString
    exit 0
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
