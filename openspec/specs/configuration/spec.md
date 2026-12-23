# configuration Specification

## Purpose

Describes the configuration file: where the archive is, which providers are read, and how a first configuration and the
provider branding are made.

## Requirements

### Requirement: Archive folder
The setting `archive` SHALL be the only setting for the storage location, and the layout inside the archive SHALL be the
same for every user.

#### Scenario: Archive folder set
- **WHEN** `archive` names a folder
- **THEN** all photos, reports, books and portal data are written below that folder

#### Scenario: Archive folder missing
- **WHEN** `archive` is not set
- **THEN** the tool ends with an error that names the setting and the configuration file

### Requirement: Provider list
The tool SHALL accept providers as a list of names or as one table per provider with the optional settings `url`,
`name`, `color` and `logo`.

#### Scenario: List of names
- **WHEN** the configuration has `providers = ["demo"]`
- **THEN** the portal is `https://demo.ouderportaal.nl` and the display name is `Demo`

#### Scenario: Provider table
- **WHEN** the configuration has a table `providers.demo` with `url` and `name`
- **THEN** the tool uses that portal and display name

#### Scenario: File names keep the provider key
- **WHEN** the display name or URL of a provider changes
- **THEN** new files and stored portal data still use the provider key, and stored photos are not downloaded again

#### Scenario: Unknown provider setting
- **WHEN** a provider table has a setting other than `url`, `name`, `color` and `logo`
- **THEN** the tool ends with an error that names the setting, before it sends a request

### Requirement: Provider key
A provider key SHALL consist of lowercase letters, digits and hyphens, and SHALL not be `manifest`, which is the name of
a file of the archive.

#### Scenario: Invalid key
- **WHEN** a provider key contains another character, such as an uppercase letter or a dot
- **THEN** the tool ends with an error that names the key, before it sends a request to any provider

### Requirement: Accepted portal addresses
The tool SHALL accept only portal addresses with `https` and a host below `ouderportaal.nl`, without user name, port or
path.

#### Scenario: Other host
- **WHEN** `url` is `https://demo.example` or `https://demo.ouderportaal.nl.example`
- **THEN** the tool ends with an error before it sends a request

#### Scenario: Not encrypted
- **WHEN** `url` starts with `http://`
- **THEN** the tool ends with an error before it sends a request

### Requirement: First configuration
`init` SHALL ask for the archive folder and one or more portal addresses, and SHALL write the configuration file when
there is none.

#### Scenario: No configuration yet
- **WHEN** the user enters an archive folder and `https://demo.ouderportaal.nl`
- **THEN** a configuration file with that folder and the provider `demo` exists, and the tool names the next command

#### Scenario: Provider name only
- **WHEN** the user enters `demo` as the portal address
- **THEN** the tool uses `https://demo.ouderportaal.nl`

#### Scenario: Pasted address
- **WHEN** the user enters `demo.ouderportaal.nl` or `https://demo.ouderportaal.nl/auth/login`
- **THEN** the tool uses `https://demo.ouderportaal.nl`

#### Scenario: Folder cannot be made
- **WHEN** the archive folder does not exist and cannot be made
- **THEN** the tool reports it and writes no configuration file

#### Scenario: Windows path
- **WHEN** the archive folder contains backslashes or spaces
- **THEN** the written configuration file reads back as the same folder

#### Scenario: Configuration exists
- **WHEN** a configuration file exists
- **THEN** `init` leaves it unchanged and only fetches branding that is missing

### Requirement: Fetched branding
`init` SHALL read the logo and main colour of each provider from the portal's public theme files, without a token or
cookie, and SHALL store them in the archive.

#### Scenario: Theme with logo and colour
- **WHEN** the portal names a theme with a logo and a main colour
- **THEN** both are stored in the archive for that provider

#### Scenario: Logo for a coloured background
- **WHEN** the theme gives a hexadecimal background colour for the logo
- **THEN** that background colour is stored with the logo

#### Scenario: Branding not available
- **WHEN** a theme file is missing or the portal does not answer
- **THEN** `init` reports it, continues with the next provider and ends without an error

### Requirement: Branding is checked
The tool SHALL use fetched branding only when the colour is a hexadecimal colour and the logo is an SVG, PNG or JPEG
file of at most 1 MB, and SHALL request theme files only from the portal's own host.

#### Scenario: Unexpected colour
- **WHEN** the main colour is not a hexadecimal colour
- **THEN** the colour is ignored and the logo is still used

#### Scenario: Unexpected file name
- **WHEN** a theme or logo name contains a path or another host
- **THEN** the tool sends no request for it and treats the branding as not available

### Requirement: Own branding wins
Values for `name`, `color` and `logo` in the configuration SHALL take the place of fetched values.

#### Scenario: Own colour
- **WHEN** the configuration sets `color` and a fetched colour exists
- **THEN** the book uses the colour from the configuration

#### Scenario: Relative logo path
- **WHEN** `logo` is a relative path
- **THEN** it is read relative to the folder of the configuration file
