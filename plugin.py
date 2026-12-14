from qgis.PyQt.QtWidgets import (QAction, QCheckBox, QDialog, QDialogButtonBox,
                                 QFileDialog, QLabel, QMessageBox, QPlainTextEdit, QPushButton,
                                 QVBoxLayout)
from qgis.core import (Qgis, QgsProject, QgsVectorLayer, QgsFeatureRequest, QgsGeometry,
                       QgsCoordinateTransform, QgsVectorFileWriter)
from .noms import cables, boitiers, lire_syno

CHAMP = "USERREFERE"
DISTANCE = 2.0  # metres
PREFIXE = "TRI - "


class TriCables:
    def __init__(self, iface):
        self.iface = iface
        self.action = None

    def initGui(self):
        self.action = QAction("Tri cables", self.iface.mainWindow())
        self.action.triggered.connect(self.lancer)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("Tri cables", self.action)

    def unload(self):
        self.iface.removeToolBarIcon(self.action)
        self.iface.removePluginMenu("Tri cables", self.action)

    def lancer(self):
        dlg = QDialog(self.iface.mainWindow())
        dlg.setWindowTitle("Tri cables")
        dlg.resize(420, 420)
        v = QVBoxLayout(dlg)
        bouton = QPushButton("Choisir le syno (Excel)...")
        v.addWidget(bouton)
        v.addWidget(QLabel("Ou collez les noms des cables :"))
        zone = QPlainTextEdit()
        syno = {"texte": ""}

        def choisir():
            fichier, _ = QFileDialog.getOpenFileName(dlg, "Syno", "", "Excel (*.xlsm *.xlsx)")
            if not fichier:
                return
            try:
                syno["texte"] = lire_syno(fichier)
            except Exception as e:
                QMessageBox.warning(dlg, "Tri cables", "Syno illisible : %s" % e)
                return
            bouton.setText("Syno charge : %d cables" % len(cables(syno["texte"])))

        bouton.clicked.connect(choisir)
        v.addWidget(zone)
        autour = QCheckBox("Garder aussi les boitiers, chambres et poteaux de ces cables")
        autour.setChecked(True)
        v.addWidget(autour)
        boutons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        boutons.accepted.connect(dlg.accept)
        boutons.rejected.connect(dlg.reject)
        v.addWidget(boutons)
        if dlg.exec():
            self.trier(syno["texte"] + "\n" + zone.toPlainText(), autour.isChecked())

    def couches(self, genre):
        sortie = []
        for c in QgsProject.instance().mapLayers().values():
            if isinstance(c, QgsVectorLayer) and not c.name().startswith(PREFIXE) and c.geometryType() == genre:
                sortie.append(c)
        return sortie

    def trier(self, texte, autour):
        demandes = cables(texte)
        boites = boitiers(texte)
        trouves, resultats, geometries, scr = set(), [], [], None

        # 1. les cables
        for c in self.couches(Qgis.GeometryType.Line):
            if c.fields().indexOf(CHAMP) < 0:
                continue
            ids = []
            for f in c.getFeatures():
                nom = str(f[CHAMP] or "").strip().upper()
                if nom and nom in demandes:
                    ids.append(f.id())
                    trouves.add(nom)
                    g = QgsGeometry(f.geometry())
                    if scr is None:
                        scr = c.crs()
                    elif c.crs() != scr:
                        g.transform(QgsCoordinateTransform(c.crs(), scr, QgsProject.instance()))
                    geometries.append(g)
            if ids:
                resultats.append((c, ids))

        if not trouves:
            QMessageBox.warning(self.iface.mainWindow(), "Tri cables",
                                "Aucun cable trouve. Verifiez que la couche des cables est chargee.")
            return

        # 2. les points poses sur ces cables
        if autour:
            trace = QgsGeometry.unaryUnion(geometries)
            for c in self.couches(Qgis.GeometryType.Point):
                t = QgsCoordinateTransform(c.crs(), scr, QgsProject.instance())
                ids = []
                # les boitiers du syno sont choisis par leur nom
                if boites and c.fields().indexOf(CHAMP) >= 0:
                    ids = [f.id() for f in c.getFeatures()
                           if str(f[CHAMP] or "").strip().upper() in boites]
                    if ids:
                        resultats.append((c, ids))
                        continue
                for f in c.getFeatures():
                    g = QgsGeometry(f.geometry())
                    if g.isEmpty():
                        continue
                    if c.crs() != scr:
                        g.transform(t)
                    if g.distance(trace) <= DISTANCE:
                        ids.append(f.id())
                if ids:
                    resultats.append((c, ids))

        # 3. nouvelles couches, puis enregistrement
        chemin, _ = QFileDialog.getSaveFileName(self.iface.mainWindow(), "Enregistrer la carte",
                                                "tri_cables.gpkg", "GeoPackage (*.gpkg)")
        if chemin and not chemin.lower().endswith(".gpkg"):
            chemin += ".gpkg"
        groupe = QgsProject.instance().layerTreeRoot().insertGroup(0, "Tri cables")
        erreurs = []
        for i, (source, ids) in enumerate(resultats):
            couche = source.materialize(QgsFeatureRequest().setFilterFids(ids))
            nom = PREFIXE + source.name()
            if chemin:
                o = QgsVectorFileWriter.SaveVectorOptions()
                o.driverName = "GPKG"
                o.layerName = source.name()
                # 'fid' d'origine ignore pour eviter les conflits
                o.attributes = [k for k, champ in enumerate(couche.fields()) if champ.name().lower() != "fid"]
                if i:
                    o.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
                r = QgsVectorFileWriter.writeAsVectorFormatV3(
                    couche, chemin, QgsProject.instance().transformContext(), o)
                if r[0] == QgsVectorFileWriter.WriterError.NoError:
                    couche = QgsVectorLayer(chemin + "|layername=" + source.name(), nom, "ogr")
                else:
                    erreurs.append(source.name())
            couche.setName(nom)
            if source.renderer():
                couche.setRenderer(source.renderer().clone())
            if source.labeling():
                couche.setLabeling(source.labeling().clone())
                couche.setLabelsEnabled(source.labelsEnabled())
            QgsProject.instance().addMapLayer(couche, False)
            groupe.addLayer(couche)

        manquants = sorted(demandes - trouves)
        message = "%d cables trouves." % len(trouves)
        if manquants:
            message += "\n\nIntrouvables :\n" + "\n".join(manquants)
        if erreurs:
            message += "\n\nNon enregistres : " + ", ".join(erreurs)
        if not chemin:
            message += "\n\nCarte non enregistree."
        QMessageBox.information(self.iface.mainWindow(), "Tri cables", message)
