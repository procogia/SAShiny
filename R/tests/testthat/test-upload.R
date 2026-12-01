# Dataset upload conversion (spec section 7).

upload_spec <- list(
  type = "dataset", target = "work.adsl",
  columns = list(
    list(name = "usubjid", type = "character"),
    list(name = "age", type = "numeric"),
    list(name = "trtsdt", type = "date")
  )
)

write_csv <- function(lines, name = "adsl.csv") {
  path <- file.path(tempfile("sashiny-up-"), name)
  dir.create(dirname(path))
  writeLines(lines, path)
  .sashiny_upload_file(path, name)
}

test_that("uploads resolve from TRUE, paths, fileInput values and upload files", {
  base <- tempdir()
  expect_null(.sashiny_resolve_upload(NULL, upload_spec, base))
  expect_error(.sashiny_resolve_upload(TRUE, upload_spec, base), "no sample")
  sample <- .sashiny_resolve_upload(TRUE, c(upload_spec, sample = "data/x.csv"), base)
  expect_identical(sample$name, "x.csv")
  expect_identical(sample$path, file.path(base, "data/x.csv"))
  shiny_value <- data.frame(name = "real.csv", datapath = "/tmp/0.csv")
  expect_identical(.sashiny_resolve_upload(shiny_value, upload_spec, base)$name, "real.csv")
  expect_identical(.sashiny_resolve_upload("/tmp/y.CSV", upload_spec, base)$name, "y.CSV")
})

test_that("column names are sanitised like the Python library", {
  expect_identical(
    .sashiny_sanitize_names(c("a b", "1x", "A_B", "\u00e9")),
    c("a_b", "_1x", "A_B_2", "_")
  )
  long <- strrep("x", 40)
  expect_identical(
    .sashiny_sanitize_names(c(long, long)),
    c(strrep("x", 32), paste0(strrep("x", 30), "_2"))
  )
})

test_that("CSV uploads convert declared and inferred columns", {
  upload <- write_csv(c(
    "USUBJID,AGE,TRTSDT,extra num,note,hex",
    "S1,45,2024-01-02,1.5,hi,0x1A",
    "S2,,,2,,1"
  ))
  read <- .sashiny_read_upload(upload, upload_spec)
  df <- read$df
  expect_identical(names(df), c("USUBJID", "AGE", "TRTSDT", "extra_num", "note", "hex"))
  expect_identical(read$datetimes, list(TRTSDT = "date"))
  expect_identical(df$AGE, c(45, NA))
  expect_s3_class(df$TRTSDT, "Date")
  expect_true(is.numeric(df$extra_num))
  expect_identical(df$note, c("hi", ""))
  expect_true(is.character(df$hex))
})

test_that("in a one-column CSV every line after the header is a row", {
  # Spec section 7: an empty line is a missing value; the final terminator adds no row (#164).
  read_text <- function(text) {
    path <- tempfile(fileext = ".csv")
    writeBin(charToRaw(text), path) # exact line endings
    .sashiny_read_upload(.sashiny_upload_file(path, "a.csv"),
                         list(type = "dataset", target = "work.a"))$df
  }
  cases <- list(
    list("A\nx\n\ny\n", c("x", "", "y")),
    list("A\r\nx\r\n\r\ny\r\n", c("x", "", "y")),
    list("A\n\n", ""),
    list("A\nx\n\n", c("x", "")),
    list("A\nx", "x"),
    list("A\n\"\"\n\n", c("", "")),
    list("A\n", character(0))
  )
  for (case in cases) {
    df <- suppressWarnings(read_text(case[[1]]))
    expect_identical(names(df), "A", label = case[[1]])
    expect_identical(df$A, case[[2]], label = case[[1]])
  }
  expect_identical(read_text("A,B\nx,1\n\ny,2\n")$A, c("x", "y"))
})

test_that("bad uploads are rejected with V014 messages", {
  expect_error(
    .sashiny_read_upload(write_csv(c("USUBJID,AGE", "S1,40")), upload_spec),
    "no column trtsdt"
  )
  expect_error(
    .sashiny_read_upload(write_csv(c("USUBJID,AGE,TRTSDT", "S1,old,2024-01-01")), upload_spec),
    "not numbers"
  )
  expect_error(
    .sashiny_read_upload(write_csv(c("USUBJID,AGE,TRTSDT", "S1,4,01/02/2024")), upload_spec),
    "YYYY-MM-DD"
  )
  xlsx_only <- upload_spec
  xlsx_only$accept <- list("xlsx")
  expect_error(.sashiny_read_upload(write_csv("a"), xlsx_only), "not accepted")
  expect_error(
    .sashiny_read_upload(.sashiny_upload_file(tempfile(fileext = ".csv")), upload_spec),
    "file not found"
  )
  big <- write_csv(c("a", rep("1", 1000)))
  expect_error(
    .sashiny_read_upload(big, list(type = "dataset", target = "work.a", max_size_mb = 0.0001)),
    "MB"
  )
  err <- tryCatch(.sashiny_read_upload(write_csv("a"), xlsx_only), error = function(e) e)
  expect_s3_class(err, "sashiny_upload_error")
})

test_that("a literal NA in a date column is rejected (parity with Python)", {
  upload <- write_csv(c("USUBJID,AGE,TRTSDT", "S1,45,NA"))
  expect_error(.sashiny_read_upload(upload, upload_spec), "YYYY-MM-DD")
})

test_that("a whitespace-only numeric cell in xlsx is missing (parity with Python)", {
  skip_if_not_installed("openxlsx")
  dir <- tempfile("sashiny-up-")
  dir.create(dir)
  df <- data.frame(USUBJID = c("S1", "S2"), AGE = c(50, " "), TRTSDT = c("2024-01-01", "2024-01-02"))
  openxlsx::write.xlsx(df, file.path(dir, "adsl.xlsx"))
  read <- .sashiny_read_upload(.sashiny_upload_file(file.path(dir, "adsl.xlsx")), upload_spec)
  expect_identical(read$df$AGE[1], 50)
  expect_true(is.na(read$df$AGE[2]))
})

test_that("a character column drops the .0 of integer-valued floats (parity with Python)", {
  skip_if_not_installed("openxlsx")
  dir <- tempfile("sashiny-up-")
  dir.create(dir)
  spec <- list(
    type = "dataset", target = "work.adsl",
    columns = list(list(name = "code", type = "character"))
  )
  df <- data.frame(code = c(1.0, 1.5))
  openxlsx::write.xlsx(df, file.path(dir, "adsl.xlsx"))
  read <- .sashiny_read_upload(.sashiny_upload_file(file.path(dir, "adsl.xlsx")), spec)
  expect_identical(read$df$code, c("1", "1.5"))
})

test_that("xlsx and xpt uploads are read", {
  skip_if_not_installed("openxlsx")
  skip_if_not_installed("haven")
  dir <- tempfile("sashiny-up-")
  dir.create(dir)
  df <- data.frame(USUBJID = "S1", AGE = 50, TRTSDT = as.Date("2024-03-01"))
  openxlsx::write.xlsx(df, file.path(dir, "adsl.xlsx"))
  read <- .sashiny_read_upload(.sashiny_upload_file(file.path(dir, "adsl.xlsx")), upload_spec)
  expect_identical(read$df$AGE, 50)
  expect_identical(read$df$TRTSDT, as.Date("2024-03-01"))
  haven::write_xpt(df, file.path(dir, "adsl.xpt"))
  read <- .sashiny_read_upload(.sashiny_upload_file(file.path(dir, "adsl.xpt")), upload_spec)
  expect_identical(read$df$USUBJID, "S1")
  bad <- file.path(dir, "bad.xlsx")
  writeLines("not a workbook", bad)
  expect_no_warning(
    expect_error(.sashiny_read_upload(.sashiny_upload_file(bad), upload_spec), "could not read")
  )
})

test_that("a malformed xlsx is one upload error in any language (#187)", {
  skip_if_not_installed("openxlsx")
  skip_if_not_installed("withr")
  withr::local_language("de")
  unzip_failed <- gettextf("error %d in extracting from zip file", 1L, domain = "R-utils")
  skip_if(startsWith(unzip_failed, "error"), "German R messages are not available here")
  bad <- tempfile(fileext = ".xlsx")
  writeLines("not a workbook", bad)
  expect_no_warning(
    expect_error(
      .sashiny_read_upload(.sashiny_upload_file(bad), upload_spec),
      paste0("could not read ", basename(bad), ": ", unzip_failed),
      fixed = TRUE,
      class = "sashiny_upload_error"
    )
  )
})

test_that("warnings from a good upload still reach the caller (#187)", {
  upload <- .sashiny_upload_file(tempfile(fileext = ".csv"))
  local_mocked_bindings(.sashiny_check_upload = function(...) invisible(NULL))
  local_mocked_bindings(.sashiny_read_file = function(upload) {
    warning("reader note")
    list(df = data.frame(USUBJID = "S1", AGE = 50, TRTSDT = as.Date("2024-03-01")),
         all_text = FALSE)
  })
  expect_warning(read <- .sashiny_read_upload(upload, upload_spec), "reader note", fixed = TRUE)
  expect_identical(read$df$USUBJID, "S1")
})
