"""Checking for a newer release and updating an installed copy (FEAT-0014).

``versions`` compares release tags, ``releases`` asks GitHub for the latest release, ``service``
keeps the result, checks periodically and (later phases) stages and applies an update.
An update is only ever started by an explicit request of an administrator.
"""
