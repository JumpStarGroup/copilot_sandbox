function Read-AcaFirstTarget {
    param([Parameter(Mandatory)][string]$Path)

    $profile = Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
    if ($profile -isnot [pscustomobject] -or
        (($profile.PSObject.Properties.Name | Sort-Object) -join ',') -cne 'location,prefix,subscriptionId') {
        throw 'Use only subscriptionId, location and prefix in the non-secret target profile.'
    }
    if ($profile.subscriptionId -isnot [string] -or
        $profile.subscriptionId -notmatch '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' -or
        $profile.location -isnot [string] -or $profile.location -cnotmatch '^[a-z][a-z0-9]{1,23}$' -or
        $profile.prefix -isnot [string] -or $profile.prefix -cnotmatch '^[a-z][a-z0-9]{2,11}$') {
        throw 'Specify a subscription UUID, canonical Azure region, and a 3-12 character lowercase alphanumeric prefix.'
    }
    $subscription = $profile.subscriptionId.ToLowerInvariant()
    $location = $profile.location
    $prefix = $profile.prefix
    $group = "rg-$prefix-$location"
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes("$subscription/$group"))
        $suffix = ([BitConverter]::ToString($bytes)).Replace('-', '').ToLowerInvariant().Substring(0, 8)
    } finally { $sha.Dispose() }
    [pscustomobject]@{
        Subscription = $subscription
        Location = $location
        Group = $group
        Environment = "cae-$prefix-$location"
        Registry = "acr$prefix$suffix"
        Server = "mysql-$prefix-$suffix"
        Workspace = "log-$prefix-$location"
        Vnet = "vnet-$prefix-$location"
        Zone = "$prefix-$suffix.mysql.database.azure.com"
    }
}
