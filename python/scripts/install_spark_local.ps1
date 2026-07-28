[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$NoSmokeTest,
    [string]$PythonCommand = "py"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$pythonProjectPath = [System.IO.Path]::GetFullPath(
    (Join-Path $PSScriptRoot "..")
)
$virtualEnvironmentPath = Join-Path $pythonProjectPath ".venv"
$virtualEnvironmentPythonPath = Join-Path `
    $virtualEnvironmentPath `
    "Scripts\python.exe"
$javaPackageId = "EclipseAdoptium.Temurin.17.JDK"

function Get-CompatibleJava {
    $candidatePaths = [System.Collections.Generic.List[string]]::new()

    if ($env:JAVA_HOME) {
        $candidatePaths.Add((Join-Path $env:JAVA_HOME "bin\java.exe"))
    }

    $javaCommand = Get-Command "java" -ErrorAction SilentlyContinue
    if ($javaCommand) {
        $candidatePaths.Add($javaCommand.Source)
    }

    $javaRoots = @(
        (Join-Path $env:ProgramFiles "Eclipse Adoptium"),
        (Join-Path $env:ProgramFiles "Java")
    )
    foreach ($javaRoot in $javaRoots) {
        if (-not (Test-Path -LiteralPath $javaRoot -PathType Container)) {
            continue
        }
        Get-ChildItem -LiteralPath $javaRoot -Directory |
            Sort-Object -Property Name -Descending |
            ForEach-Object {
                $candidatePaths.Add(
                    (Join-Path $_.FullName "bin\java.exe")
                )
            }
    }

    foreach ($candidatePath in ($candidatePaths | Select-Object -Unique)) {
        if (-not (Test-Path -LiteralPath $candidatePath -PathType Leaf)) {
            continue
        }
        $versionOutput = (& $candidatePath -version 2>&1 | Out-String)
        $versionMatch = [regex]::Match(
            $versionOutput,
            'version\s+"(?<major>\d+)'
        )
        if (-not $versionMatch.Success) {
            continue
        }
        $majorVersion = [int]$versionMatch.Groups["major"].Value
        if ($majorVersion -lt 17) {
            continue
        }
        return [pscustomobject]@{
            Executable = [System.IO.Path]::GetFullPath($candidatePath)
            Home = [System.IO.Path]::GetFullPath(
                (Split-Path (Split-Path $candidatePath -Parent) -Parent)
            )
            MajorVersion = $majorVersion
            VersionOutput = $versionOutput.Trim()
        }
    }

    return $null
}

function Install-CompatibleJava {
    $wingetCommand = Get-Command "winget" -ErrorAction SilentlyContinue
    if (-not $wingetCommand) {
        throw (
            "WinGet is required to install Java automatically. " +
            "Install Microsoft App Installer, then rerun this script."
        )
    }

    Write-Host "Installing Eclipse Temurin JDK 17 with WinGet..."
    & $wingetCommand.Source install `
        --id $javaPackageId `
        --exact `
        --source winget `
        --accept-package-agreements `
        --accept-source-agreements `
        --disable-interactivity
    if ($LASTEXITCODE -ne 0) {
        throw "WinGet failed to install $javaPackageId."
    }
}

function Set-JavaEnvironment {
    param(
        [Parameter(Mandatory)]
        [string]$JavaHomePath,
        [switch]$Persist
    )

    $javaBinPath = Join-Path $JavaHomePath "bin"
    $env:JAVA_HOME = $JavaHomePath
    $pathParts = $env:Path -split ";"
    if ($pathParts -notcontains $javaBinPath) {
        $env:Path = "$javaBinPath;$env:Path"
    }

    if (-not $Persist) {
        return
    }

    [Environment]::SetEnvironmentVariable(
        "JAVA_HOME",
        $JavaHomePath,
        "User"
    )
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $userPathParts = @()
    if ($userPath) {
        $userPathParts = $userPath -split ";"
    }
    if ($userPathParts -notcontains $javaBinPath) {
        $updatedUserPath = (
            @($userPathParts | Where-Object { $_ }) + $javaBinPath
        ) -join ";"
        [Environment]::SetEnvironmentVariable(
            "Path",
            $updatedUserPath,
            "User"
        )
    }
}

function Invoke-SparkSmokeTest {
    param(
        [Parameter(Mandatory)]
        [string]$PythonPath
    )

    $env:PYSPARK_PYTHON = $PythonPath
    $env:PYSPARK_DRIVER_PYTHON = $PythonPath
    $env:SPARK_LOCAL_IP = "127.0.0.1"
    $smokeTest = @'
import pyarrow as pa
from pyspark.sql import SparkSession

spark = (
    SparkSession.builder
    .master("local[2]")
    .appName("saga-spark-smoke-test")
    .config("spark.ui.enabled", "false")
    .config("spark.driver.host", "127.0.0.1")
    .getOrCreate()
)

try:
    def identity(batches):
        yield from batches

    count = spark.range(8).mapInArrow(identity, "id BIGINT").count()
    if count != 8:
        raise RuntimeError(f"unexpected Spark row count: {count}")
finally:
    spark.stop()
'@

    Write-Host "Running local Spark mapInArrow smoke test..."
    & $PythonPath -c $smokeTest
    if ($LASTEXITCODE -ne 0) {
        throw "The local Spark smoke test failed."
    }
}

$java = Get-CompatibleJava
if (-not $java) {
    if ($CheckOnly) {
        throw "Java 17 or later is not installed or discoverable."
    }
    Install-CompatibleJava
    $java = Get-CompatibleJava
    if (-not $java) {
        throw (
            "Java was installed but could not be discovered. " +
            "Open a new terminal and rerun this script."
        )
    }
}

Set-JavaEnvironment -JavaHomePath $java.Home -Persist:(-not $CheckOnly)
Write-Host "Using Java $($java.MajorVersion) at $($java.Home)"

if (-not (Test-Path -LiteralPath $virtualEnvironmentPythonPath -PathType Leaf)) {
    if ($CheckOnly) {
        throw "Python virtual environment is missing: $virtualEnvironmentPath"
    }
    $python = Get-Command $PythonCommand -ErrorAction SilentlyContinue
    if (-not $python) {
        throw "Python command is unavailable: $PythonCommand"
    }
    Write-Host "Creating Python environment at $virtualEnvironmentPath..."
    & $python.Source -m venv $virtualEnvironmentPath
    if ($LASTEXITCODE -ne 0) {
        throw "Python failed to create the virtual environment."
    }
}

if (-not $CheckOnly) {
    Write-Host "Installing Saga with Spark and development dependencies..."
    Push-Location $pythonProjectPath
    try {
        & $virtualEnvironmentPythonPath -m pip install --upgrade pip
        if ($LASTEXITCODE -ne 0) {
            throw "pip upgrade failed."
        }
        & $virtualEnvironmentPythonPath -m pip install `
            --editable ".[spark,dev]"
        if ($LASTEXITCODE -ne 0) {
            throw "Saga Spark dependency installation failed."
        }
    }
    finally {
        Pop-Location
    }
}
else {
    & $virtualEnvironmentPythonPath -c (
        "import pyarrow, pyspark; " +
        "print('PyArrow', pyarrow.__version__); " +
        "print('PySpark', pyspark.__version__)"
    )
    if ($LASTEXITCODE -ne 0) {
        throw "PySpark or PyArrow is missing from the virtual environment."
    }
}

if (-not $NoSmokeTest) {
    Invoke-SparkSmokeTest -PythonPath $virtualEnvironmentPythonPath
}

Write-Host ""
Write-Host "Local Spark is ready."
Write-Host "Activate with: $virtualEnvironmentPath\Scripts\Activate.ps1"
Write-Host "Use saga.MessageRecorder.to_spark() for partitioned ZIP ingestion."
