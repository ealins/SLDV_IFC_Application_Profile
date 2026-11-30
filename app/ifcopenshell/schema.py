"""Class hierarchy and attribute order of the IFC entities read by the browser reader (IFC2X3 and IFC4)."""
from __future__ import annotations

ELEMENTS = ["IfcWall", "IfcWallStandardCase", "IfcWallElementedCase", "IfcSlab", "IfcSlabStandardCase", "IfcSlabElementedCase", "IfcBeam", "IfcBeamStandardCase",
            "IfcColumn", "IfcColumnStandardCase", "IfcDoor", "IfcDoorStandardCase", "IfcWindow", "IfcWindowStandardCase", "IfcCovering", "IfcPlate",
            "IfcPlateStandardCase", "IfcMember", "IfcMemberStandardCase", "IfcRoof", "IfcStair", "IfcStairFlight", "IfcRamp", "IfcRampFlight", "IfcRailing",
            "IfcCurtainWall", "IfcBuildingElementProxy", "IfcFooting", "IfcPile", "IfcChimney", "IfcShadingDevice", "IfcBuildingElementPart",
            "IfcFurnishingElement", "IfcFurniture", "IfcOpeningElement", "IfcOpeningStandardCase", "IfcElementAssembly", "IfcDistributionElement",
            "IfcFlowSegment", "IfcFlowTerminal", "IfcFlowFitting", "IfcDiscreteAccessory", "IfcMechanicalFastener", "IfcVirtualElement", "IfcGeographicElement"]
PARENT = {
    "IFCWALLSTANDARDCASE": "IFCWALL", "IFCWALLELEMENTEDCASE": "IFCWALL", "IFCSLABSTANDARDCASE": "IFCSLAB", "IFCSLABELEMENTEDCASE": "IFCSLAB",
    "IFCBEAMSTANDARDCASE": "IFCBEAM", "IFCCOLUMNSTANDARDCASE": "IFCCOLUMN", "IFCDOORSTANDARDCASE": "IFCDOOR", "IFCWINDOWSTANDARDCASE": "IFCWINDOW",
    "IFCPLATESTANDARDCASE": "IFCPLATE", "IFCMEMBERSTANDARDCASE": "IFCMEMBER", "IFCOPENINGSTANDARDCASE": "IFCOPENINGELEMENT",
    "IFCOPENINGELEMENT": "IFCFEATUREELEMENTSUBTRACTION", "IFCFEATUREELEMENTSUBTRACTION": "IFCFEATUREELEMENT", "IFCFEATUREELEMENT": "IFCELEMENT",
    "IFCFURNITURE": "IFCFURNISHINGELEMENT", "IFCFURNISHINGELEMENT": "IFCELEMENT", "IFCELEMENTASSEMBLY": "IFCELEMENT",
    "IFCFLOWSEGMENT": "IFCDISTRIBUTIONFLOWELEMENT", "IFCFLOWTERMINAL": "IFCDISTRIBUTIONFLOWELEMENT", "IFCFLOWFITTING": "IFCDISTRIBUTIONFLOWELEMENT",
    "IFCDISTRIBUTIONFLOWELEMENT": "IFCDISTRIBUTIONELEMENT", "IFCDISTRIBUTIONELEMENT": "IFCELEMENT",
    "IFCMECHANICALFASTENER": "IFCELEMENTCOMPONENT", "IFCDISCRETEACCESSORY": "IFCELEMENTCOMPONENT", "IFCELEMENTCOMPONENT": "IFCELEMENT",
    "IFCVIRTUALELEMENT": "IFCELEMENT", "IFCGEOGRAPHICELEMENT": "IFCELEMENT", "IFCBUILDINGELEMENT": "IFCELEMENT", "IFCBUILTELEMENT": "IFCELEMENT",
    "IFCELEMENT": "IFCPRODUCT", "IFCSPATIALSTRUCTUREELEMENT": "IFCPRODUCT", "IFCPRODUCT": "IFCOBJECT", "IFCOBJECT": "IFCOBJECTDEFINITION",
    "IFCOBJECTDEFINITION": "IFCROOT", "IFCPROJECT": "IFCOBJECTDEFINITION", "IFCSPACE": "IFCSPATIALSTRUCTUREELEMENT", "IFCSITE": "IFCSPATIALSTRUCTUREELEMENT",
    "IFCBUILDING": "IFCSPATIALSTRUCTUREELEMENT", "IFCBUILDINGSTOREY": "IFCSPATIALSTRUCTUREELEMENT",
    "IFCRELAGGREGATES": "IFCRELDECOMPOSES", "IFCRELNESTS": "IFCRELDECOMPOSES", "IFCRELDECOMPOSES": "IFCRELATIONSHIP",
    "IFCRELASSOCIATESMATERIAL": "IFCRELASSOCIATES", "IFCRELASSOCIATES": "IFCRELATIONSHIP", "IFCRELDEFINESBYPROPERTIES": "IFCRELDEFINES",
    "IFCRELDEFINES": "IFCRELATIONSHIP", "IFCRELDEFINESBYTYPE": "IFCRELDEFINES", "IFCRELATIONSHIP": "IFCROOT", "IFCRELCONTAINEDINSPATIALSTRUCTURE": "IFCRELCONNECTS", "IFCRELCONNECTS": "IFCRELATIONSHIP",
    "IFCPROPERTYSET": "IFCPROPERTYSETDEFINITION", "IFCELEMENTQUANTITY": "IFCPROPERTYSETDEFINITION", "IFCPROPERTYSETDEFINITION": "IFCPROPERTYDEFINITION",
    "IFCPROPERTYDEFINITION": "IFCROOT", "IFCBOOLEANCLIPPINGRESULT": "IFCBOOLEANRESULT",
}
for _e in ELEMENTS:
    _u = _e.upper()
    PARENT.setdefault(_u, "IFCBUILDINGELEMENT")
CAMEL = {k: k for k in []}
_NAMES = ELEMENTS + ["IfcElement", "IfcProduct", "IfcBuildingElement", "IfcBuiltElement", "IfcProject", "IfcSite", "IfcBuilding", "IfcBuildingStorey", "IfcSpace",
                     "IfcMaterialLayerSetUsage", "IfcMaterialLayerSet", "IfcMaterialLayer", "IfcMaterial", "IfcMaterialList", "IfcMaterialConstituentSet",
                     "IfcMaterialProfileSet", "IfcMaterialProfileSetUsage", "IfcRelAggregates", "IfcRelNests", "IfcPropertySet", "IfcElementQuantity",
                     "IfcPropertySingleValue", "IfcFeatureElement", "IfcDistributionFlowElement", "IfcElementComponent"]
for _n in _NAMES:
    CAMEL[_n.upper()] = _n


def camel(t: str) -> str:
    if t in CAMEL:
        return CAMEL[t]
    return "Ifc" + t[3:].capitalize() if t.startswith("IFC") else t


def is_subtype(t: str, base: str) -> bool:
    while t:
        if t == base:
            return True
        t = PARENT.get(t)
    return False


ROOT = ["GlobalId", "OwnerHistory", "Name", "Description"]
PRODUCT = ROOT + ["ObjectType", "ObjectPlacement", "Representation", "Tag"]
ATTRS = {
    "IFCPRODUCT": PRODUCT + ["PredefinedType"],
    "IFCPROJECT": ROOT + ["ObjectType", "LongName", "Phase", "RepresentationContexts", "UnitsInContext"],
    "IFCRELDECOMPOSES": ROOT + ["RelatingObject", "RelatedObjects"],
    "IFCRELASSOCIATESMATERIAL": ROOT + ["RelatedObjects", "RelatingMaterial"],
    "IFCRELDEFINESBYPROPERTIES": ROOT + ["RelatedObjects", "RelatingPropertyDefinition"],
    "IFCRELDEFINESBYTYPE": ROOT + ["RelatedObjects", "RelatingType"],
    "IFCRELCONTAINEDINSPATIALSTRUCTURE": ROOT + ["RelatedElements", "RelatingStructure"],
    "IFCPROPERTYSET": ROOT + ["HasProperties"],
    "IFCELEMENTQUANTITY": ROOT + ["MethodOfMeasurement", "Quantities"],
    "IFCPROPERTYSINGLEVALUE": ["Name", "Description", "NominalValue", "Unit"],
    "IFCMATERIALLAYERSETUSAGE": ["ForLayerSet", "LayerSetDirection", "DirectionSense", "OffsetFromReferenceLine", "ReferenceExtent"],
    "IFCMATERIALLAYERSET": ["MaterialLayers", "LayerSetName", "Description"],
    "IFCMATERIALLAYER": ["Material", "LayerThickness", "IsVentilated", "Name", "Description", "Category", "Priority"],
    "IFCMATERIAL": ["Name", "Description", "Category"],
    "IFCMATERIALLIST": ["Materials"],
    "IFCLOCALPLACEMENT": ["PlacementRelTo", "RelativePlacement"],
    "IFCAXIS2PLACEMENT3D": ["Location", "Axis", "RefDirection"],
    "IFCAXIS2PLACEMENT2D": ["Location", "RefDirection"],
    "IFCCARTESIANPOINT": ["Coordinates"],
    "IFCDIRECTION": ["DirectionRatios"],
    "IFCPRODUCTDEFINITIONSHAPE": ["Name", "Description", "Representations"],
    "IFCSHAPEREPRESENTATION": ["ContextOfItems", "RepresentationIdentifier", "RepresentationType", "Items"],
    "IFCEXTRUDEDAREASOLID": ["SweptArea", "Position", "ExtrudedDirection", "Depth"],
    "IFCRECTANGLEPROFILEDEF": ["ProfileType", "ProfileName", "Position", "XDim", "YDim"],
    "IFCARBITRARYCLOSEDPROFILEDEF": ["ProfileType", "ProfileName", "OuterCurve"],
    "IFCPOLYLINE": ["Points"],
    "IFCINDEXEDPOLYCURVE": ["Points", "Segments", "SelfIntersect"],
    "IFCCARTESIANPOINTLIST2D": ["CoordList", "TagList"],
    "IFCCARTESIANPOINTLIST3D": ["CoordList", "TagList"],
    "IFCFACETEDBREP": ["Outer"],
    "IFCCLOSEDSHELL": ["CfsFaces"],
    "IFCOPENSHELL": ["CfsFaces"],
    "IFCSHELLBASEDSURFACEMODEL": ["SbsmBoundary"],
    "IFCFACE": ["Bounds"],
    "IFCFACEOUTERBOUND": ["Bound", "Orientation"],
    "IFCFACEBOUND": ["Bound", "Orientation"],
    "IFCPOLYLOOP": ["Polygon"],
    "IFCTRIANGULATEDFACESET": ["Coordinates", "Normals", "Closed", "CoordIndex", "PnIndex"],
    "IFCPOLYGONALFACESET": ["Coordinates", "Closed", "Faces", "PnIndex"],
    "IFCINDEXEDPOLYGONALFACE": ["CoordIndex"],
    "IFCMAPPEDITEM": ["MappingSource", "MappingTarget"],
    "IFCREPRESENTATIONMAP": ["MappingOrigin", "MappedRepresentation"],
    "IFCCARTESIANTRANSFORMATIONOPERATOR3D": ["Axis1", "Axis2", "LocalOrigin", "Scale", "Axis3"],
    "IFCBOOLEANRESULT": ["Operator", "FirstOperand", "SecondOperand"],
    "IFCSIUNIT": ["Dimensions", "UnitType", "Prefix", "Name"],
    "IFCCONVERSIONBASEDUNIT": ["Dimensions", "UnitType", "Name", "ConversionFactor"],
    "IFCMEASUREWITHUNIT": ["ValueComponent", "UnitComponent"],
    "IFCUNITASSIGNMENT": ["Units"],
}
IFC2X3_ELEMENT = PRODUCT  # IFC2X3 elements have no PredefinedType on most classes; extra index is harmless


def attributes(t: str, schema: str) -> list[str]:
    x = t
    while x:
        if x in ATTRS:
            return ATTRS[x]
        x = PARENT.get(x)
    return []


# inverse name -> (relationship type, forward attribute that points at the element, many)
INVERSE = {
    "IsDecomposedBy": ("IFCRELDECOMPOSES", "RelatingObject", True),
    "Decomposes": ("IFCRELDECOMPOSES", "RelatedObjects", True),
    "HasAssociations": ("IFCRELASSOCIATES", "RelatedObjects", True),
    "IsDefinedBy": ("IFCRELDEFINES", "RelatedObjects", True),
    "ContainedInStructure": ("IFCRELCONTAINEDINSPATIALSTRUCTURE", "RelatedElements", True),
}
