# Вносит решения из resheniya-143.csv. Запускать из корня репозитория.
param([string]$Csv = "resheniya-143.csv", [string]$Py = ".\.venv\Scripts\python.exe")
$rows = @(Import-Csv -Path $Csv -Delimiter ";" -Encoding UTF8 | Where-Object { $_.decision })
Write-Host "Решений в файле: $($rows.Count)"
$n = 0
foreach ($r in $rows) {
    & $Py scripts\qa_tool review overlap $r.overlap_key --decision $r.decision --by "Степанов П.В." --note $r.note
    if ($LASTEXITCODE -ne 0) { Write-Host "Остановка на $($r.overlap_key), внесено: $n"; exit 1 }
    $n++
}
Write-Host "Внесено: $n"
