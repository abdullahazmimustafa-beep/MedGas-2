"""MedGas Recalc: recalculates a network whose routes the engineer completed or changed by hand.

Python only, no agent. Independent of the engine bundle: it reads a finished run of medgas_architect (state.pkl,
plan.json, network.json), never edits the bundle or that run, and reuses the bundle's gas assignment, calculation,
drawing export, validation and workbook by import, so there is one copy of every table and equation.

It never changes a route. It joins only gaps smaller than a stated tolerance, says where, and stops with a list
of problems when the drawing cannot be read without guessing.
"""
VERSION = "MedGas-Recalc 0.3.2-experiment"
