@echo off
rem Double-clic sur Windows : lance le site (Docker Desktop doit etre installe et ouvert).
cd /d "%~dp0"
docker info >nul 2>&1 || (echo Docker n'est pas lance : ouvrir Docker Desktop puis relancer. & pause & exit /b 1)
docker volume create meduses_trajectories >nul
docker volume create meduses_multi >nul
docker run --rm -v meduses_trajectories:/data alpine test -s /data/pelagia_trajectories.csv
if errorlevel 1 (
  if exist flowmap\pelagia_trajectories.csv (
    echo Chargement des trajectoires, quelques minutes...
    docker run --rm -i -v meduses_trajectories:/data alpine sh -c "cat > /data/pelagia_trajectories.csv" < flowmap\pelagia_trajectories.csv
  ) else if exist flowmap\pelagia_trajectories.csv.gz (
    echo Chargement des trajectoires compressees, quelques minutes...
    docker run --rm -i -v meduses_trajectories:/data alpine sh -c "gunzip -c > /data/pelagia_trajectories.csv" < flowmap\pelagia_trajectories.csv.gz
  ) else (
    echo Telechargement des trajectoires, 3,4 Go, quelques minutes...
    curl.exe -L --fail -# "https://seafile.lirmm.fr/d/ecd03d7915e745a082fe/files/?p=%%2Fpelagia_trajectories.csv&dl=1" -o flowmap\pelagia_trajectories.csv
    if errorlevel 1 (
      echo Telechargement impossible : les fusions de flowmaps ne marcheront pas. Mettre le fichier dans flowmap\ et relancer.
    ) else (
      docker run --rm -i -v meduses_trajectories:/data alpine sh -c "cat > /data/pelagia_trajectories.csv" < flowmap\pelagia_trajectories.csv
    )
  )
)
docker compose up -d --build
echo Site : http://localhost:8080  ^(le premier demarrage prend 1 a 2 minutes^)
start http://localhost:8080
pause
