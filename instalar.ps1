# Alexa UI Kit - instalador para Windows (chamado por instalar.bat)
# Verifica/instala Python 3.10+, cria .venv, instala dependencias, baixa AutoHotkey v2 portatil
# oficial, confere a integridade, gera ui-kit.bat (se faltar) e roda o self-test.
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Kit = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Kit

$AhkUrl    = 'https://www.autohotkey.com/download/ahk-v2.zip'
$AhkSha256 = 'd7f5b40cfadcdab20cf3f1534d0a27bc7cc1a269731e4c4dad8525ca018f1e45'  # AutoHotkey 2.0.35 (pacote oficial em 23/12/2026)

function Passo($n, $t) { Write-Host ""; Write-Host "[$n/6] $t" -ForegroundColor Cyan }
function Ok($t)   { Write-Host "   OK  $t" -ForegroundColor Green }
function Aviso($t){ Write-Host "   AVISO  $t" -ForegroundColor Yellow }
function Falha($t){ Write-Host ""; Write-Host "   ERRO: $t" -ForegroundColor Red; exit 1 }

function Test-Py($exe, $pre) {
    try {
        $v = & $exe @pre -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $v) {
            $p = $v.Trim().Split('.')
            if ([int]$p[0] -eq 3 -and [int]$p[1] -ge 10) { return $v.Trim() }
        }
    } catch {}
    return $null
}

function Find-Python {
    $cands = @()
    if (Get-Command py -ErrorAction SilentlyContinue) { $cands += ,@('py', @('-3')) }
    if (Get-Command python -ErrorAction SilentlyContinue) { $cands += ,@('python', @()) }
    foreach ($d in @("$env:LocalAppData\Programs\Python", "$env:ProgramFiles")) {
        if (Test-Path $d) {
            Get-ChildItem $d -Directory -Filter 'Python3*' -ErrorAction SilentlyContinue |
                Sort-Object Name -Descending | ForEach-Object {
                    $e = Join-Path $_.FullName 'python.exe'
                    if (Test-Path $e) { $cands += ,@($e, @()) }
                }
        }
    }
    foreach ($c in $cands) {
        $v = Test-Py $c[0] $c[1]
        if ($v) { return @{ Exe = $c[0]; Pre = $c[1]; Ver = $v } }
    }
    return $null
}

Write-Host "Alexa UI Kit - instalador" -ForegroundColor White
Write-Host "Pasta do kit: $Kit"

# ---------------------------------------------------------------- 1. Python
Passo 1 "Verificando o Python 3.10 ou superior..."
$py = Find-Python
if (-not $py) {
    Aviso "Python 3.10+ nao encontrado. Tentando instalar automaticamente com o winget..."
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Falha "O winget nao esta disponivel neste Windows. Instale o Python 3.12 em https://www.python.org/downloads/ (marque 'Add python.exe to PATH') e rode instalar.bat de novo."
    }
    & winget install --id Python.Python.3.12 -e --scope user --accept-package-agreements --accept-source-agreements --silent
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
    $py = Find-Python
    if (-not $py) { Falha "Nao consegui instalar o Python automaticamente. Instale em https://www.python.org/downloads/ e rode instalar.bat de novo." }
}
Ok "Python $($py.Ver) encontrado."

# ---------------------------------------------------------------- 2. Ambiente virtual
Passo 2 "Criando o ambiente virtual (.venv)..."
$VenvPy = Join-Path $Kit '.venv\Scripts\python.exe'
if (-not (Test-Path $VenvPy)) {
    & $py.Exe @($py.Pre) -m venv (Join-Path $Kit '.venv')
    if (-not (Test-Path $VenvPy)) { Falha "Nao foi possivel criar o .venv." }
}
Ok "Ambiente virtual pronto."

# ---------------------------------------------------------------- 3. Dependencias
Passo 3 "Instalando as dependencias Python (requirements.txt)..."
& $VenvPy -m pip install --upgrade pip --quiet --disable-pip-version-check
& $VenvPy -m pip install -r (Join-Path $Kit 'requirements.txt') --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { Falha "Falha ao instalar as dependencias. Verifique a conexao com a internet." }
Ok "Dependencias instaladas."

# ---------------------------------------------------------------- 4. AutoHotkey v2
Passo 4 "Preparando o AutoHotkey v2 portatil..."
$AhkExe = Join-Path $Kit 'ahk\AutoHotkey64.exe'
if (Test-Path $AhkExe) {
    Ok "AutoHotkey v2 ja esta na pasta ahk\."
} else {
    $zip = Join-Path $env:TEMP 'alexa-ui-kit-ahk-v2.zip'
    try {
        Invoke-WebRequest -Uri $AhkUrl -OutFile $zip -UseBasicParsing
    } catch {
        Falha "Nao consegui baixar o AutoHotkey v2 de $AhkUrl. Verifique a internet."
    }
    $hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
    if ($hash -eq $AhkSha256) {
        Ok "Integridade conferida (SHA256 do pacote oficial AutoHotkey 2.0.35)."
    } else {
        Aviso "O pacote oficial mudou desde a publicacao deste instalador (SHA256 $hash). Vou conferir a assinatura digital."
    }
    $tmp = Join-Path $env:TEMP ('alexa-ui-kit-ahk-' + [guid]::NewGuid().ToString('N'))
    Expand-Archive -Path $zip -DestinationPath $tmp -Force
    $exeTmp = Join-Path $tmp 'AutoHotkey64.exe'
    if (-not (Test-Path $exeTmp)) { Falha "O pacote baixado nao contem AutoHotkey64.exe." }
    $sig = Get-AuthenticodeSignature $exeTmp
    if ($sig.Status -eq 'Valid') {
        Ok "Assinatura digital valida: $($sig.SignerCertificate.Subject)"
    } elseif ($hash -ne $AhkSha256) {
        Falha "O AutoHotkey baixado nao passou na verificacao de integridade nem de assinatura. Instalacao interrompida."
    } else {
        Aviso "Assinatura digital nao verificada ($($sig.Status)), mas o SHA256 confere com o pacote oficial."
    }
    $ver = (Get-Item $exeTmp).VersionInfo.ProductVersion
    if ($ver -and -not $ver.StartsWith('2.')) { Falha "Versao inesperada do AutoHotkey: $ver" }
    New-Item -ItemType Directory -Force (Join-Path $Kit 'ahk') | Out-Null
    Copy-Item -Path (Join-Path $tmp '*') -Destination (Join-Path $Kit 'ahk') -Recurse -Force
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item $zip -Force -ErrorAction SilentlyContinue
    Ok "AutoHotkey v2 $ver instalado em ahk\."
}

# ---------------------------------------------------------------- 5. Launcher
Passo 5 "Conferindo o atalho ui-kit.bat..."
if (-not (Test-Path (Join-Path $Kit 'ui-kit.bat'))) {
    Falha "ui-kit.bat nao encontrado na pasta do kit. Extraia o .zip completo antes de instalar."
}
New-Item -ItemType Directory -Force (Join-Path $Kit 'screenshots') | Out-Null
Ok "Atalho ui-kit.bat pronto. Exemplos: ui-kit self-test | ui-kit grid-shot"

# ---------------------------------------------------------------- 6. Self-test
Passo 6 "Rodando o self-test (nao mexe no mouse nem no foco das janelas)..."
$json = & $VenvPy (Join-Path $Kit 'ui_kit.py') self-test
$rc = $LASTEXITCODE
$json | ForEach-Object { Write-Host "   $_" }
Write-Host ""
if ($rc -eq 0) {
    Write-Host "==========================================================" -ForegroundColor Green
    Write-Host " TUDO CERTO! O Alexa UI Kit esta instalado e funcionando." -ForegroundColor Green
    Write-Host "==========================================================" -ForegroundColor Green
    Write-Host " Para usar, abra o Prompt de Comando nesta pasta e digite, por exemplo:"
    Write-Host "    ui-kit self-test"
    Write-Host "    ui-kit grid-shot"
    Write-Host "    ui-kit grid-shot --zoom G5"
    exit 0
} else {
    Write-Host "==========================================================" -ForegroundColor Red
    Write-Host " O self-test falhou. Veja o JSON acima para saber qual item falhou." -ForegroundColor Red
    Write-Host "==========================================================" -ForegroundColor Red
    exit 1
}
