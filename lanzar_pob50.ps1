# Corridas adicionales con poblacion 50 (por si la sintonizacion oficial es N = 50 y 2N = 100)
$env:OMP_NUM_THREADS = "1"; $env:OPENBLAS_NUM_THREADS = "1"; $env:MKL_NUM_THREADS = "1"
New-Item -ItemType Directory -Force -Path logs | Out-Null
foreach ($m in "industrial", "residencial", "comercial") {
    $nombre = "${m}_pob50_degsi"
    $argumentos = "-u optimizar.py --entradas entradas_$m --pob 50 --gen_max 3000 --degradacion si"
    Start-Process -FilePath "python" -ArgumentList $argumentos -WindowStyle Minimized `
        -RedirectStandardOutput "logs\$nombre.txt" -RedirectStandardError "logs\${nombre}_error.txt"
    Write-Host "Lanzada: $nombre"
}
