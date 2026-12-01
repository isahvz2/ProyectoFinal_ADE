# Corridas finales con la configuracion elegida en la sintonizacion (criterio: menos evaluaciones)
#   industrial : poblacion 200, G = 670  (134 000 evaluaciones; la de 100 necesita 241 000)
#   residencial: poblacion 100, G = 610  ( 61 000 evaluaciones; la de 200 necesita 154 000)
#   comercial  : poblacion 100, G = 1130 (113 000 evaluaciones; la de 200 necesita 188 000)
# Uso: powershell -ExecutionPolicy Bypass -File .\lanzar_finales.ps1
$env:OMP_NUM_THREADS = "1"; $env:OPENBLAS_NUM_THREADS = "1"; $env:MKL_NUM_THREADS = "1"
New-Item -ItemType Directory -Force -Path logs | Out-Null
$config = @( @("industrial", 200, 670), @("residencial", 100, 610), @("comercial", 100, 1130) )
foreach ($c in $config) {
  $m = $c[0]; $pob = $c[1]; $G = $c[2]
  foreach ($deg in "si", "no") {
    $tipo = if ($deg -eq "si") { "con" } else { "sin" }
    $salida = "resultados\$m\final_pob${pob}_G${G}_${tipo}_degradacion"
    $argumentos = "-u optimizar.py --entradas entradas_$m --pob $pob --gen_max $G --degradacion $deg --salida $salida"
    Start-Process -FilePath "python" -ArgumentList $argumentos -WindowStyle Minimized `
      -RedirectStandardOutput "logs\final_${m}_deg${deg}.txt" -RedirectStandardError "logs\final_${m}_deg${deg}_error.txt"
    Write-Host "Lanzada final: $m pob $pob G $G degradacion $deg"
  }
}
Write-Host "`n6 corridas finales en marcha."
