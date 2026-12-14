def classFactory(iface):
    from .plugin import TriCables
    return TriCables(iface)
