# Cuando terminen TODAS las corridas: calcula el G minimo de cada microrred
foreach ($m in "industrial", "residencial", "comercial") { python sintonizar.py "resultados\$m" }
