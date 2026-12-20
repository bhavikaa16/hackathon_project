param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("primary", "fallback", "gemini", "cache_only")]
    [string]$Profile,
    [string]$GeminiApiKey = "",
    [string]$StackName = "aadesh",
    [string]$Region = "ap-south-1"
)

$ErrorActionPreference = "Stop"

$fnName = aws cloudformation describe-stacks `
    --stack-name $StackName `
    --region $Region `
    --query "Stacks[0].Outputs[?OutputKey=='ExtractFunctionName'].OutputValue" `
    --output text

if ($LASTEXITCODE -ne 0 -or -not $fnName) {
    throw "Could not resolve ExtractFunctionName from stack '$StackName' in '$Region'."
}

$curEnvJson = aws lambda get-function-configuration `
    --function-name $fnName `
    --region $Region `
    --query "Environment.Variables" `
    --output json

$envVars = $curEnvJson | ConvertFrom-Json
$hash = @{}
$envVars.PSObject.Properties | ForEach-Object { $hash[$_.Name] = [string]$_.Value }
$hash["AADESH_MODEL_PROFILE"] = $Profile
if ($GeminiApiKey) {
    $hash["GEMINI_API_KEY"] = $GeminiApiKey
}

$payload = @{ Variables = $hash } | ConvertTo-Json -Compress
$tmpFile = Join-Path $env:TEMP "aadesh-lambda-env.json"
[System.IO.File]::WriteAllText($tmpFile, $payload, [System.Text.UTF8Encoding]::new($false))

try {
    aws lambda update-function-configuration `
        --function-name $fnName `
        --region $Region `
        --environment "file://$tmpFile" `
        --query "{FunctionName:FunctionName,LastUpdateStatus:LastUpdateStatus,Profile:Environment.Variables.AADESH_MODEL_PROFILE}" `
        --output table
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to update Lambda configuration."
    }
}
finally {
    if (Test-Path $tmpFile) {
        Remove-Item -Force $tmpFile
    }
}
