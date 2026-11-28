# Extrai a melhor configuração encontrada pelo irace e grava configuracao_irace.json,
# que o notebook do experimento lê na seção 7. Evita transcrever os valores à mão.
#
# Imprime o ID da configuração escolhida: confira que ele bate com o primeiro ID da
# linha "Best configurations" do log do irace antes de usar o resultado.
#
# Uso:  Rscript extrair_configuracao.R [irace.Rdata] [configuracao_irace.json]

args <- commandArgs(trailingOnly = TRUE)
entrada <- if (length(args) >= 1) args[1] else "execucao/irace.Rdata"
saida   <- if (length(args) >= 2) args[2] else "configuracao_irace.json"

library(irace)
if (!file.exists(entrada)) stop("não encontrei ", entrada)
load(entrada)

melhor <- NULL
if (exists("getFinalElites")) {
  melhor <- try(getFinalElites(iraceResults, n = 1L), silent = TRUE)
  if (inherits(melhor, "try-error")) melhor <- NULL
}
if (is.null(melhor)) {   # alternativa, caso a função não exista nesta versão
  elites <- iraceResults$allConfigurations[iraceResults$iterationElites, , drop = FALSE]
  melhor <- elites[nrow(elites), , drop = FALSE]
}

id <- if (".ID." %in% colnames(melhor)) melhor[[".ID."]] else NA
melhor <- removeConfigurationsMetaData(melhor)

campos <- c("taxa", "decaimento", "log10tempfinal", "scores")
faltando <- setdiff(campos, colnames(melhor))
if (length(faltando) > 0)
  stop("parâmetros ausentes em ", entrada, ": ", paste(faltando, collapse = ", "))

json <- sprintf(
  '{\n "configuracao_id": %s,\n "taxa": %s,\n "decaimento": %s,\n "log10tempfinal": %s,\n "scores": "%s",\n "fonte": "%s"\n}\n',
  if (is.na(id)) "null" else as.character(id),
  format(melhor[["taxa"]], digits = 10),
  format(melhor[["decaimento"]], digits = 10),
  format(melhor[["log10tempfinal"]], digits = 10),
  as.character(melhor[["scores"]]),
  normalizePath(entrada, winslash = "/", mustWork = FALSE))

cat(json, file = saida)
cat("configuração escolhida: ID", as.character(id), "\n")
cat("CONFIRA que esse ID é o primeiro da linha 'Best configurations' do log.\n\n")
cat(json)
cat("\ngravado em", saida, "\n")
