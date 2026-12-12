"""MedGas Takeoff: reads a hospital drawing whose medical-gas pipes are already drawn in full (one layer per gas)
and calculates flow and pressure drop on that network.

It draws nothing and never writes to the input drawing. Every table, formula and sizing rule is imported from the
engine bundle (medgas_architect); nothing is copied here.
"""
VERSION = "MedGas-Takeoff 0.1.1"
