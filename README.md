# Nick Heim's AutoPkg recipes for Windows

All the recipes are in YAML format and therefore require a minimal version 2.3 for AutoPkg

## About this repo:

This repo is the evolution of more than 5 years of automating various Windows software packages @ ETHZ.
There are more than 20 custom AutoPkg processors in [`SharedProcessors/`](SharedProcessors/) to solve a lot of tasks around packaging.

## Using the recipes in this repo:

Add this repo to AutoPkg, then run recipes:

- `autopkg.py repo-add https://github.com/autopkg/NickETH-recipes`
- `autopkg run GIMP-Win64.build.recipe.yaml` (download and prepare GIMP for uploading to a deployment system)
- `autopkg run GIMP-Win64.BMS.recipe.yaml` (download, prepare and upload GIMP to a baramundi maanagement system)

## Python Requirements:

`requirements-processors.txt` contains the python modules required for the AutoPkg processors used by this repo

Example pip command:

- `pip install --requirement requirements-processors.txt`

And the Playwright package needs some more initialization by installing the Chromium browser in the background.

- `py -m playwright install --no-shell chromium`

## AutoPkg Recipe Repo Requirements:

The following repos are needed by some of the recipes in this repo, because they contain unique shared processors.
Just run these commands to download them:
- `autopkg.py repo-add https://github.com/NickETH/sebtomasi-recipes`
- `autopkg.py repo-add https://github.com/NickETH/haircut-recipes`
- `autopkg.py repo-add https://github.com/autopkg/n8felton-recipes`
- `autopkg.py repo-add https://github.com/autopkg/jazzace-recipes`

## Requirements for BMS recipes:

To use the baramundi import recipe,<br>
the following varibles need to be specified in the AutoPkg config.json file:<br>
  ```
  "BMS_IMPORT_OU_GUID": "11111111-ABCD-1234-ABCD-12345678ABCD",
  "BMS_IMPORT_PATH_TST": "\\\\domain\\path",
  "BMS_SERVER1": "server.domain.tld",
  "BMS_SERVER_PORT": "443",
  "BMS_USERNAME": "domain\user",
  ```
  And we need the baramundi <b>bConnect Powershell module</b>.
  <br>Unfortunately, the version from NuGet is pretty old. Therefore we are going to update it, with latest code from Github.
  <br> And we need to store credentials to access the BMS bConnect API.
  <br> Use <b>Initialize-AutoPkgBMS.ps1</b> script from here to install all the necessary stuff for BMS:
  https://github.com/NickETH/autopkg-win-scripts
  
  ## Missing BMS recipes:

Only a few of my recipes have the full chain of `download - build - BMS` recipes.
This is, because we keep most of the BMS recipes for our own use on an internal server.
If you need more BMS recipes, please file an issue on Github. 
