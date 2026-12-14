"""Domain model: one waste collection entry (OOP: constructor, access modifiers)."""


class CollectionRecord:
    def __init__(self, date, barangay, purok, waste_type, weight_kg, collector=""):
        self.date = date
        self.barangay = barangay
        self.purok = purok
        self.waste_type = waste_type
        self.weight_kg = weight_kg
        self.collector = collector
        self._notes = []            # protected: for subclasses and this module
        self.__checksum = self.__make_checksum()   # private (name-mangled)

    def __make_checksum(self):
        return hash((self.date, self.barangay, self.purok, self.waste_type, self.weight_kg))

    def add_note(self, text):
        self._notes.append(text)

    def weight_tons(self):
        return self.weight_kg / 1000

    def is_unchanged(self):
        return self.__checksum == self.__make_checksum()
