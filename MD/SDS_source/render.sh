#!/bin/sh
# Build the SDS .docx. Needs Node and the "docx" npm package; set DOCX_MODULE
# to its path if it is not resolvable from here. Runs twice so figure
# references resolve to printed figure numbers (figorder.json).
cd "$(dirname "$0")"
export DOCX_MODULE="${DOCX_MODULE:-docx}"
node build_sds.js && node build_sds.js
