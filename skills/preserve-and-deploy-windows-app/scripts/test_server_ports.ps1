#requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateSet('BeforeUpdate', 'AfterStart')]
    [string]$Mode = 'BeforeUpdate',

    [ValidateRange(1, 65535)]
    [int[]]$Port,

    [string]$ManifestPath
)

$ErrorActionPreference = 'Stop'

function Get-TargetsFromManifest {
    param([Parameter(Mandatory = $true)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Manifest does not exist: $Path"
    }
    $manifest = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    $targets = @()
    foreach ($process in $manifest.processes) {
        if ($null -eq $process.port) {
            continue
        }
        $targets += [pscustomobject]@{
            Name         = [string]$process.name
            Port         = [int]$process.port
            ExpectedPath = ([string]$process.runtimePath).Replace('/', '\')
        }
    }
    return $targets
}

function Get-PortOwners {
    param([Parameter(Mandatory = $true)][int]$TargetPort)

    $connections = @(Get-NetTCPConnection -State Listen -LocalPort $TargetPort -ErrorAction SilentlyContinue)
    $owners = @()
    foreach ($ownerPid in @($connections | Select-Object -ExpandProperty OwningProcess -Unique)) {
        $process = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $ownerPid" -ErrorAction SilentlyContinue
        $owners += [pscustomobject]@{
            Pid            = [int]$ownerPid
            Name           = if ($null -ne $process) { [string]$process.Name } else { $null }
            ExecutablePath = if ($null -ne $process) { [string]$process.ExecutablePath } else { $null }
            CommandLine    = if ($null -ne $process) { [string]$process.CommandLine } else { $null }
        }
    }
    return $owners
}

if ([string]::IsNullOrWhiteSpace($ManifestPath) -and ($null -eq $Port -or $Port.Count -eq 0)) {
    throw 'Provide -ManifestPath or at least one -Port.'
}

$targets = @()
if (-not [string]::IsNullOrWhiteSpace($ManifestPath)) {
    $targets += @(Get-TargetsFromManifest -Path $ManifestPath)
}
foreach ($manualPort in @($Port)) {
    $targets += [pscustomobject]@{
        Name         = "port-$manualPort"
        Port         = [int]$manualPort
        ExpectedPath = $null
    }
}

$duplicatePorts = @($targets | Group-Object -Property Port | Where-Object { $_.Count -gt 1 })
if ($duplicatePorts.Count -gt 0) {
    throw "Duplicate target ports: $($duplicatePorts.Name -join ', ')"
}

$checks = @()
$blocked = $false
foreach ($target in $targets) {
    $owners = @(Get-PortOwners -TargetPort $target.Port)
    $reasons = @()

    if ($Mode -eq 'BeforeUpdate') {
        if ($owners.Count -gt 0) {
            $blocked = $true
            $reasons += 'Target port is still listening after the named PM2 process was stopped. Do not terminate an unknown owner automatically.'
        }
    }
    else {
        if ($owners.Count -eq 0) {
            $blocked = $true
            $reasons += 'Expected target port is not listening after startup.'
        }
        elseif ($owners.Count -gt 1) {
            $blocked = $true
            $reasons += 'More than one process owner was returned for the target port.'
        }

        if ($owners.Count -eq 1 -and -not [string]::IsNullOrWhiteSpace($target.ExpectedPath)) {
            $commandLine = ([string]$owners[0].CommandLine).Replace('/', '\')
            if ([string]::IsNullOrWhiteSpace($commandLine) -or $commandLine.IndexOf($target.ExpectedPath, [System.StringComparison]::OrdinalIgnoreCase) -lt 0) {
                $blocked = $true
                $reasons += 'Listening process command line does not resolve to the manifest runtime path.'
            }
        }
    }

    $checks += [pscustomobject]@{
        ProcessName  = $target.Name
        Port         = $target.Port
        ExpectedPath = $target.ExpectedPath
        Owners       = $owners
        Passed       = ($reasons.Count -eq 0)
        Reasons      = $reasons
    }
}

$result = [pscustomobject]@{
    Status    = if ($blocked) { 'BLOCKED' } else { 'PASSED' }
    Mode      = $Mode
    CheckedAt = [DateTime]::UtcNow.ToString('o')
    Checks    = $checks
}

$result | ConvertTo-Json -Depth 8
if ($blocked) {
    exit 2
}
exit 0
