# Version final (entradas de fichas tecnicas y fuentes oficiales). Uso:
#   powershell -ExecutionPolicy Bypass -File .\lanzar_v2.ps1
# 1) guarda los resultados anteriores, 2) regenera entradas, 3) prueba rapida,
# 4) lanza 12 corridas: poblacion 100 y 200, con y sin degradacion, 3000 generaciones.
# Detiene corridas anteriores que sigan abiertas (version 2 sin terminar)
Get-Process python -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
$env:OMP_NUM_THREADS = "1"; $env:OPENBLAS_NUM_THREADS = "1"; $env:MKL_NUM_THREADS = "1"
if (Test-Path resultados) {
  if (-not (Test-Path resultados_v1)) { Rename-Item resultados resultados_v1; Write-Host "Resultados anteriores -> resultados_v1" }
  else { $d = "resultados_descartado_" + (Get-Date -Format "HHmmss"); Rename-Item resultados $d; Write-Host "Corrida incompleta -> $d" }
}
if (Test-Path logs) { if (-not (Test-Path logs_v1)) { Rename-Item logs logs_v1 } else { Rename-Item logs ("logs_descartado_" + (Get-Date -Format "HHmmss")) } }
New-Item -ItemType Directory -Force -Path logs | Out-Null
python herramientas\generar_entradas.py
if ($LASTEXITCODE -ne 0) { Write-Host "ERROR generando entradas"; exit 1 }
Write-Host "Prueba rapida (unos segundos)..."
python optimizar.py --entradas entradas_residencial --pob 10 --gen_max 2 --salida prueba_v2 *> logs\prueba.txt
if ($LASTEXITCODE -ne 0) { Write-Host "ERROR en la prueba. Revise logs\prueba.txt"; exit 1 }
Write-Host "Prueba OK"
foreach ($m in "industrial", "residencial", "comercial") {
  foreach ($pob in 100, 200) {
    foreach ($deg in "si", "no") {
      $nombre = "${m}_pob${pob}_deg${deg}"
      $argumentos = "-u optimizar.py --entradas entradas_$m --pob $pob --gen_max 3000 --degradacion $deg"
      Start-Process -FilePath "python" -ArgumentList $argumentos -WindowStyle Minimized `
        -RedirectStandardOutput "logs\$nombre.txt" -RedirectStandardError "logs\${nombre}_error.txt"
      Write-Host "Lanzada: $nombre"
    }
  }
}
Write-Host "`n12 corridas en marcha. Avance:  Get-Content logs\industrial_pob200_degsi.txt -Tail 3"
