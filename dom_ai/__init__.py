"""Dominant AI: Kubla Khan, a Dominant for a simulated long-distance D/s relationship.

Layers (each one only talks to the one below it):
  __main__.py  command line
  session.py   one conversation: safety check -> model -> safety check
  persona.py   Kubla Khan's instructions, built from the SUB's KINK_SPACE
  safety.py    rules enforced in code (config/safety.json)
  space.py     reads the KINK_SPACE and works out what is in play
  llm/         the model interface; swap models in config/models.json
  runtime.py   starts the local model server (llama.cpp)
"""
