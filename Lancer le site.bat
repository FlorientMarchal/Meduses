@echo off
rem Double-clic sur Windows : lance le site (Docker Desktop doit etre installe et ouvert).
cd /d "%~dp0"
docker info >nul 2>&1 || (echo Docker n'est pas lance : ouvrir Docker Desktop puis relancer. & pause & exit /b 1)
docker volume create meduses_trajectories >nul
docker volume create meduses_multi >nul
docker run --rm -v meduses_trajectories:/data alpine test -s /data/pelagia_sample100.parquet
if errorlevel 1 (
  if exist data\pelagia_sample100.parquet (
    echo Chargement des trajectoires...
    docker run --rm -i -v meduses_trajectories:/data alpine sh -c "cat > /data/pelagia_sample100.parquet" < data\pelagia_sample100.parquet
    if exist data\pelagia_sample100.parquet.index.json docker run --rm -i -v meduses_trajectories:/data alpine sh -c "cat > /data/pelagia_sample100.parquet.index.json" < data\pelagia_sample100.parquet.index.json
  ) else (
    if exist data\pelagia_cleaned.parquet (
      echo Chargement du fichier des trajectoires, 6,7 Go, quelques minutes...
      docker run --rm -i -v meduses_trajectories:/data alpine sh -c "cat > /data/pelagia_cleaned.parquet" < data\pelagia_cleaned.parquet
    ) else (
      echo Telechargement des trajectoires, 6,7 Go, une seule fois, quelques minutes...
      curl.exe -L --fail -# "https://seafile.lirmm.fr/d/ecd03d7915e745a082fe/files/?p=%%2Fpelagia_cleaned.parquet&dl=1" | docker run --rm -i -v meduses_trajectories:/data alpine sh -c "cat > /data/pelagia_cleaned.parquet"
    )
    docker run --rm -v meduses_trajectories:/data alpine test -s /data/pelagia_cleaned.parquet
    if errorlevel 1 (
      echo Telechargement impossible : les fusions de flowmaps ne marcheront pas. Mettre data\pelagia_cleaned.parquet et relancer.
    ) else (
      echo Preparation de l'echantillon de 100 trajectoires par observation, quelques minutes...
      docker compose build api
      docker run --rm --user root -v meduses_trajectories:/traj meduses-api python /app/backend/echantillon_v5.py /traj/pelagia_cleaned.parquet /traj/pelagia_sample100.parquet
      if errorlevel 1 (
        echo Preparation impossible : les fusions ne marcheront pas. Relancer pour recommencer.
        docker run --rm -v meduses_trajectories:/data alpine rm -f /data/pelagia_sample100.parquet /data/pelagia_sample100.parquet.index.json
      )
      docker run --rm -v meduses_trajectories:/data alpine rm -f /data/pelagia_cleaned.parquet /data/pelagia_cleaned.parquet.index.json
    )
  )
)
docker compose up -d --build
echo Site : http://localhost:8080  ^(le premier demarrage prend 1 a 2 minutes^)
start http://localhost:8080
pause
