$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot
try {
    Write-Host '== Python suite =='
    python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw 'Python tests failed.' }

    Write-Host '== Web typecheck =='
    npm --prefix web run typecheck
    if ($LASTEXITCODE -ne 0) { throw 'Web typecheck failed.' }

    Write-Host '== Web lint =='
    npm --prefix web run lint
    if ($LASTEXITCODE -ne 0) { throw 'Web lint failed.' }

    Write-Host '== Web unit tests =='
    npm --prefix web run test
    if ($LASTEXITCODE -ne 0) { throw 'Web tests failed.' }

    Write-Host '== Web production build =='
    npm --prefix web run build
    if ($LASTEXITCODE -ne 0) { throw 'Web build failed.' }

    Write-Host 'All Phase 0 checks passed.'
}
finally {
    Pop-Location
}
