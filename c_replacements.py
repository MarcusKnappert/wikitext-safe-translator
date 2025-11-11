

# Define the replacement patterns as tuples (pattern, replacement)

# Part 1: Translation of the code of the images
image_replacements = [
    (r'\[\[Datei:', '[[File:'),
    (r'\|mini\s*\|', '|thumb|'),
]

# Part 2: Category and Section Modifications
continuous_text_replacements = [
    (r'<blockquote>', ''),
    (r'</blockquote>', ''),
    (r'\[\[Kategorie:Stoffgruppe\]\]', ''),
    (r'== Einzelnachweise ==', '== References =='),
    (r'\[\[Kategorie:(.*?)\]\]', '[[Category:Alkaloids]]'),  
    (r'\{\{SORTIERUNG:(.*?)\}\}', ''),  
]

# Part 3: Link Cleanup
link_cleanup_replacements = [
    (r'\[\[([\w\s-]+)\|.*?\]\]|\[\[([\w\s-]+)\]\]', '[[\\1\\2]]'),
]

# Part 4: Template patent translation - Template:Patent to Template:Cite patent
template_patent_replacements = [
    (r'(\{\{Patent)([^}]*\}\})', r'{{Cite patent\2'),
    (r'(\{\{[^}]*\|)(\s*Land)(\s*=\s*[^}]*\}\})', r'\1country\3'),
    (r'(\{\{[^}]*\|)(\s*V-Nr)(\s*=\s*[^}]*\}\})', r'\1number\3'),
    (r'(\{\{[^}]*\|)(\s*Titel)(\s*=\s*[^}]*\}\})', r'\1title\3'),
    (r'(\{\{[^}]*\|)(\s*V-Datum)(\s*=\s*[^}]*\}\})', r'\1pubdate\3'),
    (r'(\{\{[^}]*\|)(\s*Anmelder)(\s*=\s*[^}]*\}\})', r'\1assign\3'),
    (r'(\{\{[^}]*\|)(\s*Erfinder)(\s*=\s*[^}]*\}\})', r'\1invent1\3'),
    (r'(\{\{[^}]*\|)(\s*A-Datum)(\s*=\s*[^}]*\}\})', r'\1fdate\3')
    
]
    
# Combine all replacements
replacements = (
    image_replacements +
    continuous_text_replacements +
    link_cleanup_replacements + 
    template_patent_replacements
)