param(
    [string]$StackName = "aadesh",
    [string]$Region = "ap-south-1"
)

$ErrorActionPreference = "Stop"

$env:AWS_REGION = $Region
$env:AWS_DEFAULT_REGION = $Region
$env:BEDROCK_REGION = $Region

$raw = aws cloudformation describe-stacks `
    --stack-name $StackName `
    --region $Region `
    --query "Stacks[0].Outputs" `
    --output json

if ($LASTEXITCODE -ne 0) {
    throw "Failed to describe stack '$StackName' in region '$Region'."
}

$outputs = $raw | ConvertFrom-Json
$map = @{}
foreach ($o in $outputs) {
    $map[$o.OutputKey] = $o.OutputValue
}

if ($map["ApiUrl"]) { $env:API_URL = $map["ApiUrl"] }
if ($map["TableName"]) { $env:TABLE_NAME = $map["TableName"] }
if ($map["OrdersBucket"]) { $env:ORDERS_BUCKET = $map["OrdersBucket"] }
if ($map["AlertTopicArn"]) { $env:ALERT_TOPIC_ARN = $map["AlertTopicArn"] }
if ($map["StreamFlipFunctionName"]) { $env:STREAM_FLIP_FUNCTION_NAME = $map["StreamFlipFunctionName"] }
if ($map["ExtractFunctionName"]) { $env:EXTRACT_FUNCTION_NAME = $map["ExtractFunctionName"] }
if ($map["DigestFunctionArn"]) { $env:DIGEST_FUNCTION_ARN = $map["DigestFunctionArn"] }
if ($map["DigestFunctionName"]) { $env:DIGEST_FUNCTION_NAME = $map["DigestFunctionName"] }
if ($map["SchedulerRoleArn"]) { $env:SCHEDULER_ROLE_ARN = $map["SchedulerRoleArn"] }

Write-Host "Exported stack outputs from '$StackName' ($Region):"
Write-Host "  API_URL=$env:API_URL"
Write-Host "  TABLE_NAME=$env:TABLE_NAME"
Write-Host "  ORDERS_BUCKET=$env:ORDERS_BUCKET"
Write-Host "  ALERT_TOPIC_ARN=$env:ALERT_TOPIC_ARN"
Write-Host "  STREAM_FLIP_FUNCTION_NAME=$env:STREAM_FLIP_FUNCTION_NAME"
Write-Host "  EXTRACT_FUNCTION_NAME=$env:EXTRACT_FUNCTION_NAME"
Write-Host "  DIGEST_FUNCTION_ARN=$env:DIGEST_FUNCTION_ARN"
Write-Host "  DIGEST_FUNCTION_NAME=$env:DIGEST_FUNCTION_NAME"
Write-Host "  SCHEDULER_ROLE_ARN=$env:SCHEDULER_ROLE_ARN"
