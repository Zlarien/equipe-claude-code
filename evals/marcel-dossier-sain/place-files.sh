#!/usr/bin/env bash
set -eu
cp -R "$(dirname "$0")/files/." .
printf '*\n' > equipe/.gitignore
