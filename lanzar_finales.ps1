# Corridas FINALES con la configuracion elegida en la sintonizacion (poblacion y G minimo de cada microrred),
# con y sin degradacion. Con la misma semilla reproducen exactamente la generacion G de la corrida larga.
$env:OMP_NUM_THREADS = "1"; $env:OPENBLAS_NUM_THREADS = "1"; $env:MKL_NUM_THREADS = "1"
New-Item -ItemType Directory -Force -Path logs | Out-Null
$config = @( @("industrial", 200, 1050), @("residencial", 100, 1000), @("comercial", 100, 1210) )
foreach ($c in $config) {
    $m, $pob, $G = $c
    foreach ($deg in "si", "no") {
        $nombre = "final_${m}_deg${deg}"
        $salida = "resultados\$m\final_pob${pob}_G${G}_" + $(if ($deg -eq "si") {"con"} else {"sin"}) + "_degradacion"
        $argumentos = "-u optimizar.py --entradas entradas_$m --pob $pob --gen_max $G --degradacion $deg --salida $salida"
        Start-Process -FilePath "python" -ArgumentList $argumentos -WindowStyle Minimized `
            -RedirectStandardOutput "logs\$nombre.txt" -RedirectStandardError "logs\${nombre}_error.txt"
        Write-Host "Lanzada: $nombre -> $salida"
    }
}
