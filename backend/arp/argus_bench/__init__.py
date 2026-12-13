"""Measuring an Argus settings profile: the bench (spec `argus-bench`).

Outside `arp.argus` because the bench imports `arp.golden_set`, which reaches `arp.argus` again through
`arp.emerging_themes` and `arp.research` (a package cycle the guard refuses).
"""
