# Weekly Automation Script for Zodiac Channel Guru
$projectDir = "D:\ZODIAC CHANNEL GURU\ZODIAC READINGS"
$repoDir = "D:\ZODIAC CHANNEL GURU\zodiac-media"

Set-Location $projectDir

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "       ZODIAC WEEKLY BATCH SCRIPT        " -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan

# Ask for Start Date
$startDateStr = Read-Host "Enter the START date (YYYY-MM-DD) [Press Enter for today]"
if ([string]::IsNullOrWhiteSpace($startDateStr)) { $startDateStr = Get-Date -Format "yyyy-MM-dd" }
try {
    $startDate = [datetime]::ParseExact($startDateStr, "yyyy-MM-dd", $null)
} catch {
    Write-Host "Invalid date format. Please use YYYY-MM-DD." -ForegroundColor Red
    exit
}

# Ask for Time
$timeStr = Read-Host "Enter the time UTC to post daily (HH:MM) [Press Enter for 08:00]"
if ([string]::IsNullOrWhiteSpace($timeStr)) { $timeStr = "08:00" }

# Loop through 7 days
for ($i = 0; $i -lt 7; $i++) {
    $currentDate = $startDate.AddDays($i)
    $dateStr = $currentDate.ToString("yyyy-MM-dd")
    
    Write-Host "`n=========================================" -ForegroundColor Cyan
    Write-Host " Generating content for: $dateStr" -ForegroundColor Cyan
    Write-Host "=========================================" -ForegroundColor Cyan
    
    Write-Host " [1/4] Generating text..." -ForegroundColor Yellow
    python writer.py $dateStr
    if ($LASTEXITCODE -ne 0) { Write-Host "Writer failed for $dateStr. Stopping." -ForegroundColor Red; exit }
    
    Write-Host " [2/4] Generating Carousel..." -ForegroundColor Yellow
    python designer.py $dateStr
    if ($LASTEXITCODE -ne 0) { Write-Host "Designer failed for $dateStr. Stopping." -ForegroundColor Red; exit }
    
    Write-Host " [3/4] Generating Reel..." -ForegroundColor Yellow
    python reels.py $dateStr
    if ($LASTEXITCODE -ne 0) { Write-Host "Reels failed for $dateStr. Stopping." -ForegroundColor Red; exit }
    
    Write-Host " [4/4] Preparing for GitHub..." -ForegroundColor Yellow
    python prepare.py $dateStr --repo "$repoDir" --time $timeStr --approve
    if ($LASTEXITCODE -ne 0) { Write-Host "Prepare failed for $dateStr. Stopping." -ForegroundColor Red; exit }
}

Write-Host "`n=========================================" -ForegroundColor Green
Write-Host " All 7 days generated successfully!" -ForegroundColor Green
Write-Host " Pushing to GitHub..." -ForegroundColor Green
Write-Host "=========================================" -ForegroundColor Green

Set-Location $repoDir
git add .
git commit -m "Weekly batch upload ($startDateStr + 6 days)"
git push

Write-Host "`nSUCCESS! Pushed 7 days of content to GitHub." -ForegroundColor Green
Set-Location $projectDir