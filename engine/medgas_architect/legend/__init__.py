"""The engineer's fixed block legend (engine 5.0, design item 1): product data and its recognition in a drawing.

    from medgas_architect.legend import library, recognise
    lib = library.load()                              # legend.json (built by tools/build_legend.py)
    found = recognise.recognise(doc, unit_m)          # every INSERT: legend block or none, with the evidence
"""
