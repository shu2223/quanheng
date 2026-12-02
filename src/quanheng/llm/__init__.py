"""The language-model layer: optional, and never trusted.

Everything a model writes passes a check in this package before it reaches a person or a file.
The engine does not import this package; this package does not import the server.
"""
