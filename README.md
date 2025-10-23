# html_to_epub

## parsing the input html

Start from an html document created by Jekyll. That document looks like this:

```html
<style type="text/css">
  .my_style_a {}
  .my_style_b {}
</style>

<h1>Chapter Name</h1>

<h2>Subchapter Name</h2>

<p class="my_style_a">text</p>

<div class="my_style_b">
  <p>text</p>
</div>

<p>
  has a footnote
  <sup id="fnref:1">
    <a href="#fn:1" role="doc-noteref" rel="footnote">
      1
    </a>
  </sup>
</p>

<div role="doc-endnotes">
  <ol>
    <li id="fn:1">
      <p>
        footnote text
        <a href="#fnref:1" role="doc-backlink">
          &#8617;
        </a>
      </p>
    </li>
  </ol>
</div>
```

The classes are named in the source markdown file. However, all of that structure, the empty css template, the footnote ordered list, the footnote refs in sup elements, the `&#8617;` (`↩`) backlinks, the ARIA (role=) attributes, etc., is created by Jekyll. Epub likes most of it, Kepub likes less. The big problem is footnotes. We have to end up with a separate xml file for each chapter that looks like this:

```xml
<?xml version='1.0' encoding='utf-8'?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
  <head>
    <title>Chapter Name</title>
    <link rel="stylesheet" href="styles/main.css" type="text/css"/>
  </head>
  <body>

    <h1 id="Chapter Name">Chapter Name</h1>

    <h2 id="Subchapter Name">Subchapter Name</h2>

    <p>has a footnote
      <sup id="fnref1">
        <a href="fn1" role="doc-noteref" epub:type="noteref">
          [3]
        </a>
      </sup>
    </p>

    <h3>Notes</h3>

    <div role="doc-endnotes">
      <div id="fn3" epub:type="footnote" role="doc-footnote">
        <p>
          1. footnote text
          <a href="#fnref3" role="doc-backlink">
            ↩ back
          </a>
        </p>
      </div>
    </div>

  </body>
</html>
```

The critical changes are these:
- Add the `epub:type="noteref"` to the note reference (the element with `role="doc-noteref`
- Add the `epub:type="footnote"` to the footnote (the element with `role="doc-footnote"`)
- Remove the colons from the footnote and footnote reference ids.
- Distribute the footnotes for each chapter among the separate chapter files where they are referenced.
- Ensure a unique id for at least h2 elements. This is not related to footnotes, but necessary for table of contentst. The package ensures unique ids for all heading elements.

Cosmetic changes:
- Add additional characters to the link texts to make them easier to tap on small screens.
- Create each footnote as a div instead of an item in an ordered list.
- Add a footnote number before the footnote text.
- Add a heading above the notes to separate them from the chapter text.
