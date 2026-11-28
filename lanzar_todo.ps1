# Lanza en paralelo las 9 corridas del proyecto (3 microrredes):
#   sintonizacion: poblacion 100 y 200 con degradacion (6 corridas)
#   comparacion:   poblacion 200 sin degradacion      (3 corridas)
# Cada corrida escribe su avance en logs\<nombre>.txt
# Uso:  powershell -ExecutionPolicy Bypass -File .\lanzar_todo.ps1
$env:OMP_NUM_THREADS = "1"; $env:OPENBLAS_NUM_THREADS = "1"; $env:MKL_NUM_THREADS = "1"
New-Item -ItemType Directory -Force -Path logs | Out-Null
$corridas = @()
foreach ($m in "industrial", "residencial", "comercial") {
    foreach ($pob in 100, 200) { $corridas += ,@($m, $pob, "si") }
    $corridas += ,@($m, 200, "no")
}
foreach ($c in $corridas) {
    $m, $pob, $deg = $c
    $nombre = "${m}_pob${pob}_deg${deg}"
    $argumentos = "-u optimizar.py --entradas entradas_$m --pob $pob --gen_max 3000 --degradacion $deg"
    Start-Process -FilePath "python" -ArgumentList $argumentos -WindowStyle Minimized `
        -RedirectStandardOutput "logs\$nombre.txt" -RedirectStandardError "logs\${nombre}_error.txt"
    Write-Host "Lanzada: $nombre"
}
Write-Host "`n9 corridas en marcha. Avance:  Get-Content logs\industrial_pob200_degsi.txt -Tail 3"
