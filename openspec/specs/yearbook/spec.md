# yearbook Specification

## Purpose

Makes one PDF book per child per year from the archive, with the branding of the providers and a style the user can
replace.

## Requirements

### Requirement: One book per child per year
The tool SHALL make one book per child per year, named `Jaaroverzicht/<child> <year>.pdf`, also when several providers
have reports in that year.

#### Scenario: Two providers in a year
- **WHEN** a child has reports from two providers in one year
- **THEN** one book contains the reports of both, in order of date

### Requirement: Branded reports
Each report in a book SHALL show the display name of its provider, and its logo and main colour when these are known.

#### Scenario: Known branding
- **WHEN** a provider has a name, logo and colour
- **THEN** its reports show all three

#### Scenario: Two providers on one page
- **WHEN** reports of two providers follow each other
- **THEN** each report has the logo and colour of its own provider

#### Scenario: Logo for a coloured background
- **WHEN** a background colour is stored with the logo
- **THEN** the logo is shown on that colour

#### Scenario: No branding
- **WHEN** a provider has no logo and no colour
- **THEN** its reports show the display name in the neutral colours of the style

### Requirement: Cover
The cover SHALL show the branding of the provider when the book has one provider, and SHALL be neutral with the logos of
all its providers when the book has more.

#### Scenario: One provider
- **WHEN** all reports of the child in that year come from one provider
- **THEN** the cover has the logo and colour of that provider

#### Scenario: More providers
- **WHEN** the reports of the child in that year come from two providers
- **THEN** the cover has neutral colours and both logos

#### Scenario: More providers and a missing logo
- **WHEN** the reports come from two providers and one of them has no logo
- **THEN** the cover has the logo of one and the display name of the other

#### Scenario: Provider of another child
- **WHEN** another child has reports from a provider that this child does not have
- **THEN** the cover of this child does not show that provider

### Requirement: Style
The setting `style` in the table `book` SHALL be `classic` or the path of a style sheet that replaces it. The default
SHALL be `classic`.

#### Scenario: No style set
- **WHEN** the configuration has no `book` table
- **THEN** the book uses `classic`

#### Scenario: Own style sheet
- **WHEN** `style` is the path of a `.css` file
- **THEN** the book uses that style sheet in place of `classic`

#### Scenario: Style not found
- **WHEN** `style` is not `classic` and not an existing file
- **THEN** the tool ends with an error that names the setting, and existing books stay unchanged

#### Scenario: Unknown book setting
- **WHEN** the table `book` has a setting other than `style`
- **THEN** the tool ends with an error that names the setting

### Requirement: Styling per provider
The book SHALL give a style sheet a documented way to select the reports of one provider and to use that provider's main
colour.

#### Scenario: Provider selector
- **WHEN** a book contains a report of the provider `demo`
- **THEN** that report carries the documented class, the provider key `demo` and the main colour as a CSS variable
