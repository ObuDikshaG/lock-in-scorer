# OPTIONAL helper: creates the Azure resources with the Azure CLI (PowerShell).
# Not executed or tested by the author - you can do the same in the Azure Portal (see README).
# Usage:  .\infra\azure-setup.ps1 -AppName lockin-scorer-yourname
param(
  [Parameter(Mandatory=$true)][string]$AppName,        # must be globally unique
  [string]$ResourceGroup = "rg-lockin-scorer",
  [string]$Location = "centralindia",
  [string]$Sku = "F1"                                   # F1 = free tier
)
az login
az group create --name $ResourceGroup --location $Location
az appservice plan create --name "plan-$AppName" --resource-group $ResourceGroup --sku $Sku --is-linux
az webapp create --name $AppName --resource-group $ResourceGroup --plan "plan-$AppName" --runtime "PYTHON:3.12"
az webapp config appsettings set --name $AppName --resource-group $ResourceGroup --settings SCM_DO_BUILD_DURING_DEPLOYMENT=true
$secret = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 48 | ForEach-Object { [char]$_ })
az webapp config appsettings set --name $AppName --resource-group $ResourceGroup --settings SECRET_KEY=$secret
az webapp config set --name $AppName --resource-group $ResourceGroup --startup-file "bash startup.sh"
az webapp update --name $AppName --resource-group $ResourceGroup --https-only true
Write-Host "Done. Open https://$AppName.azurewebsites.net after the first deployment."
