#!/bin/sh
cd "$(dirname "$0")" || exit 1
# Finder peut utiliser le Python d'Apple même si un Python compatible est installé.
bootstrap=.venv/bin/python
if [ ! -x "$bootstrap" ]; then
    bootstrap=
    for version in 3.13 3.12 3.11; do
        for candidate in "python$version" \
            "/Library/Frameworks/Python.framework/Versions/$version/bin/python$version" \
            "/opt/homebrew/bin/python$version" "/usr/local/bin/python$version" \
            "/opt/anaconda3/bin/python$version"; do
            if command -v "$candidate" >/dev/null 2>&1; then
                bootstrap=$candidate
                break 2
            fi
        done
    done
    if [ -z "$bootstrap" ]; then
        bootstrap=$(command -v python3)
    fi
fi
if [ -z "$bootstrap" ]; then
    printf '%s\n' 'Python 3.11, 3.12 ou 3.13 est nécessaire.'
    printf '%s\n' 'Installer Python puis relancer ce fichier.'
    read -r ATELIER_ATTENTE
    exit 2
fi
"$bootstrap" scripts/launch.py "$@"
ATELIER_CODE=$?
if [ "$ATELIER_CODE" -ne 0 ] && [ "$ATELIER_CODE" -ne 130 ]; then
    printf '%s\n' 'Le lancement a échoué. Consulter le message ci-dessus puis README.md.'
    read -r ATELIER_ATTENTE
fi
exit "$ATELIER_CODE"
