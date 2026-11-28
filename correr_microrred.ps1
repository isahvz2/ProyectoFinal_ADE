# Sintonización de UNA microrred: corrida larga con población 100 y con población 200.
# Uso (PowerShell, dentro de la carpeta del proyecto):
#   .\correr_microrred.ps1 industrial
#   .\correr_microrred.ps1 residencial
#   .\correr_microrred.ps1 comercial
param([Parameter(Mandatory=$true)][string]$microrred, [int]$gen_max = 3000)
foreach ($pob in 100, 200) {
    python optimizar.py --entradas "entradas_$microrred" --pob $pob --gen_max $gen_max
}
python sintonizar.py "resultados\$microrred"
