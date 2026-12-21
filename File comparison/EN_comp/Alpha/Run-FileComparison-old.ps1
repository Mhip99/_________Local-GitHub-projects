<#
.SYNOPSIS
  Current version と Last translated version の英語版ソースを比較し、Excel レポートを生成するランチャー。
.DESCRIPTION
  file_compare_fullset.py を呼び出します。Last translated フォルダーのパスを引数で渡すか、
  未指定の場合は実行時に入力を求めます。
.EXAMPLE
  # Full set 比較（パスを対話的に入力）
  .\Run-FileComparison.ps1 -Mode Fullset
.EXAMPLE
  # Project 比較（パスを直接指定）
  .\Run-FileComparison.ps1 -Mode Project -LastTranslated "C:\...\ProjectSnapshot\s\article"
.EXAMPLE
  # 翻訳対象の文字列だけを変更とみなす（マークアップ/メタの変更は無視して Note に記載）
  .\Run-FileComparison.ps1 -Mode Project -LastTranslated "C:\...\s\article" -TranslatableOnly
#>
param(
    [ValidateSet("Fullset", "Project")]
    [string]$Mode = "Fullset",
    [string]$LastTranslated,
    [string]$Current,
    [string]$Results,
    [switch]$TranslatableOnly
)

$py = "C:\Program Files\Python311\python.exe"
$script = Join-Path $PSScriptRoot "file_compare_fullset.py"

if (-not (Test-Path $py))     { Write-Error "Python が見つかりません: $py"; exit 1 }
if (-not (Test-Path $script)) { Write-Error "スクリプトが見つかりません: $script"; exit 1 }

if (-not $LastTranslated) {
    $LastTranslated = Read-Host "Last translated version ($Mode) フォルダーのフルパスを入力してください"
}
$LastTranslated = $LastTranslated.Trim().Trim('"')
if (-not (Test-Path $LastTranslated)) { Write-Error "フォルダーが見つかりません: $LastTranslated"; exit 1 }

$cmdArgs = @($script, $LastTranslated, "--label", $Mode)
if ($Current) { $cmdArgs += @("--current", $Current) }
if ($Results) { $cmdArgs += @("--results", $Results) }
if ($TranslatableOnly) { $cmdArgs += "--translatable-only" }

Write-Host "比較を開始します (Mode=$Mode)..." -ForegroundColor Cyan
& $py @cmdArgs
