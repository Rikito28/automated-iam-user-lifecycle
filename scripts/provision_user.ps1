[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$Username,

    [Parameter(Mandatory = $false)]
    [string]$FullName = "",

    [Parameter(Mandatory = $false)]
    [string]$GroupName = "",

    [Parameter(Mandatory = $false)]
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$DisplayName = if ([string]::IsNullOrWhiteSpace($FullName)) { $Username } else { $FullName.Trim() }
$Groups = @()
if (-not [string]::IsNullOrWhiteSpace($GroupName)) {
    $Groups = $GroupName.Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" }
}

if ($DryRun) {
    $GroupList = if ($Groups.Count -gt 0) { $Groups -join ", " } else { "<none>" }
    Write-Output "[DRY-RUN] Windows PowerShell provision_user.ps1"
    Write-Output "[DRY-RUN] Would ensure local user '$Username' (FullName='$DisplayName') exists and is enabled."
    Write-Output "[DRY-RUN] Would ensure local group(s) [$GroupList] exist and add '$Username' as member."
    exit 0
}

try {
    $ExistingUser = Get-LocalUser -Name $Username -ErrorAction SilentlyContinue
    if ($null -eq $ExistingUser) {
        $RandomSecret = [Guid]::NewGuid().ToString("N") + "!Aa9"
        $SecurePassword = ConvertTo-SecureString -String $RandomSecret -AsPlainText -Force
        New-LocalUser -Name $Username -FullName $DisplayName -Password $SecurePassword -Description "Managed by IAM Lifecycle Portal" | Out-Null
        Write-Output "Created local user '$Username' ($DisplayName)."
    }
    else {
        if (-not $ExistingUser.Enabled) {
            Enable-LocalUser -Name $Username
            Write-Output "Re-enabled existing local user '$Username'."
        }
        else {
            Write-Output "Local user '$Username' already exists and is active."
        }
    }

    foreach ($Group in $Groups) {
        $ExistingGroup = Get-LocalGroup -Name $Group -ErrorAction SilentlyContinue
        if ($null -eq $ExistingGroup) {
            New-LocalGroup -Name $Group -Description "IAM Portal Managed Group" | Out-Null
            Write-Output "Created local group '$Group'."
        }

        $IsMember = Get-LocalGroupMember -Group $Group -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -eq $Username -or $_.Name -like "*\$Username" }

        if ($null -eq $IsMember) {
            Add-LocalGroupMember -Group $Group -Member $Username
            Write-Output "Added user '$Username' to group '$Group'."
        }
        else {
            Write-Output "User '$Username' is already a member of group '$Group'."
        }
    }

    exit 0
}
catch {
    [Console]::Error.WriteLine("Provisioning failed for '$Username': $($_.Exception.Message)")
    exit 1
}
