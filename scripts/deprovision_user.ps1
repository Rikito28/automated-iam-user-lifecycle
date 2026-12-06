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
    [switch]$RemoveGroupOnly,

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
    $GroupList = if ($Groups.Count -gt 0) { $Groups -join ", " } else { "<all assigned groups>" }
    Write-Output "[DRY-RUN] Windows PowerShell deprovision_user.ps1"
    Write-Output "[DRY-RUN] Target user '$Username' (FullName='$DisplayName')."
    Write-Output "[DRY-RUN] Would remove '$Username' from group(s) [$GroupList]."
    if (-not $RemoveGroupOnly) {
        Write-Output "[DRY-RUN] Would disable local user account '$Username'."
    }
    exit 0
}

try {
    $ExistingUser = Get-LocalUser -Name $Username -ErrorAction SilentlyContinue
    if ($null -eq $ExistingUser) {
        [Console]::Error.WriteLine("Deprovisioning failed: local user '$Username' not found.")
        exit 1
    }

    if ($Groups.Count -gt 0) {
        foreach ($Group in $Groups) {
            $ExistingGroup = Get-LocalGroup -Name $Group -ErrorAction SilentlyContinue
            if ($null -ne $ExistingGroup) {
                $IsMember = Get-LocalGroupMember -Group $Group -ErrorAction SilentlyContinue |
                    Where-Object { $_.Name -eq $Username -or $_.Name -like "*\$Username" }
                if ($null -ne $IsMember) {
                    Remove-LocalGroupMember -Group $Group -Member $Username
                    Write-Output "Removed user '$Username' from group '$Group'."
                }
                else {
                    Write-Output "User '$Username' is not a member of group '$Group'."
                }
            }
            else {
                Write-Output "Group '$Group' does not exist; skipping removal."
            }
        }
    }
    elseif (-not $RemoveGroupOnly) {
        $AllGroups = Get-LocalGroup -ErrorAction SilentlyContinue
        foreach ($Grp in $AllGroups) {
            $IsMember = Get-LocalGroupMember -Group $Grp.Name -ErrorAction SilentlyContinue |
                Where-Object { $_.Name -eq $Username -or $_.Name -like "*\$Username" }
            if ($null -ne $IsMember) {
                Remove-LocalGroupMember -Group $Grp.Name -Member $Username
                Write-Output "Removed user '$Username' from group '$($Grp.Name)'."
            }
        }
    }

    if (-not $RemoveGroupOnly) {
        Disable-LocalUser -Name $Username
        Write-Output "Disabled local user account '$Username'."
    }

    exit 0
}
catch {
    [Console]::Error.WriteLine("Deprovisioning failed for '$Username': $($_.Exception.Message)")
    exit 1
}
