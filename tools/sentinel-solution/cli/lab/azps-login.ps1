# Lab sign-in for the Az PowerShell engine: interactive and device sign-in are not available in this headless session
# (device login is blocked by Conditional Access in the lab tenant), so Az PowerShell is signed in with access tokens the
# signed-in Azure CLI issues. Run before each Az-engine command so the tokens are fresh. Tokens stay in memory and in Az's
# own context store; nothing is printed.
$arm = az account get-access-token --resource https://management.azure.com/ --query accessToken -o tsv
$graph = az account get-access-token --resource-type ms-graph --query accessToken -o tsv
$kv = az account get-access-token --resource https://vault.azure.net --query accessToken -o tsv
$acct = az account show --query user.name -o tsv
$sub = az account show --query id -o tsv
$tenant = az account show --query tenantId -o tsv
Connect-AzAccount -AccessToken $arm -MicrosoftGraphAccessToken $graph -KeyVaultAccessToken $kv -AccountId $acct -Tenant $tenant -Subscription $sub -WarningAction SilentlyContinue | Out-Null
