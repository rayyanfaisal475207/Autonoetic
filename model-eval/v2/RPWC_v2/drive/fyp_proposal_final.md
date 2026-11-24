---
doc_id: fyp_proposal_final
version: 1
title: AgriSense - Final FYP Proposal
owner: Maryam Aslam
authority: user_document
created: 2026-09-18
modified: 2026-09-22
---

# AgriSense: Field-Level Irrigation Advisory from Satellite NDVI and Weather Data

## 1. Objective
Predict a 7-day-ahead soil-moisture index for individual field patches and turn it into an irrigation timing advisory.

## 2. Study area and data
Three districts of Punjab: Sahiwal, Okara and Pakpattan. Sentinel-2 L2A imagery (10 m) for the 2024 and 2025 seasons, weather data from a global reanalysis product, and field labels collected with farmer partners. The target for dataset v1 is at least 1,500 labelled field patches.

## 3. Method
An LSTM with temporal attention over NDVI and weather sequences. Baselines: persistence and a random forest.

## 4. Evaluation
RMSE and R-squared on a held-out set of districts' tiles.

## 5. Team
Maryam Aslam (modelling and report), Hassan Raza (data pipeline), Noor Fatima (dashboard and evaluation).

## 6. Defense outcome (added 2026-09-24)
Passed with one condition: add a baseline comparison (the random forest above).
